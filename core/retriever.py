"""Hybrid BM25 + Vietnamese/English normalized keyword retriever for museum exhibits."""
from __future__ import annotations

import json
import math
import pathlib
import re
import unicodedata
from collections import Counter
from typing import Any


def normalize_text(text: str) -> str:
    """Lowercase and strip Vietnamese diacritics for robust fuzzy matching."""
    text = text.lower().replace("đ", "d")
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def tokenize(text: str) -> list[str]:
    norm = normalize_text(text)
    if not norm:
        return []
    return [tok for tok in norm.split() if len(tok) >= 2 or tok.isdigit()]


# Bilingual domain synonym expansion so Vietnamese/English queries hit both languages
SYNONYM_GROUPS = [
    {"da cam", "agent orange", "dioxin", "chat doc hoa hoc", "nan nhan", "victim"},
    {"bazooka", "hoa tien", "rocket launcher", "chong tang", "anti tank"},
    {"tow", "bgm 71", "ten lua", "missile"},
    {"dkz", "khong giat", "recoiless", "recoilless", "m20"},
    {"sung coi", "mortar", "60mm", "81mm"},
    {"mat na", "gas mask", "hoi doc"},
    {"gio ne vo", "geneva", "hiep dinh", "1954"},
    {"luat 10 59", "10 59", "ngo dinh diem", "may chem", "guillotine"},
    {"hoi niem", "requiem", "phong vien", "photographer", "nhiep anh"},
    {"bieu tinh", "demonstration", "protest", "phan doi", "ung ho"},
    {"bom min", "uxo", "ra pha", "mine"},
    {"ho chi minh", "bac ho", "president ho"},
    {"tuyen ngon", "declaration of independence", "1776"},
]


class MuseumKnowledgeBase:
    def __init__(self, dataset_path: pathlib.Path) -> None:
        self.dataset_path = dataset_path
        raw = json.loads(dataset_path.read_text(encoding="utf-8"))
        self.museum: dict[str, Any] = raw["museum"]
        self.exhibits: list[dict[str, Any]] = raw["exhibits"]
        self.by_id: dict[str, dict[str, Any]] = {ex["id"]: ex for ex in self.exhibits}

        # Build BM25 index over both exact accented text and diacritic-stripped text
        self._doc_tokens: list[list[str]] = []
        self._doc_tf: list[Counter[str]] = []
        self._df: Counter[str] = Counter()
        self._avg_len: float = 1.0
        self._build_index()

    def _build_index(self) -> None:
        total_len = 0
        for ex in self.exhibits:
            combined = " ".join([
                ex.get("id", ""),
                ex.get("floor_vi", ""),
                ex.get("floor_en", ""),
                ex.get("theme_vi", ""),
                ex.get("title_vi", "") * 3,  # Upweight titles
                ex.get("title_en", "") * 3,
                ex.get("content", ""),
                ex.get("visual_notes", ""),
            ])
            toks = tokenize(combined)
            self._doc_tokens.append(toks)
            tf = Counter(toks)
            self._doc_tf.append(tf)
            for term in tf:
                self._df[term] += 1
            total_len += len(toks)
        self._avg_len = max(1.0, total_len / max(1, len(self.exhibits)))

    def _expand_query_tokens(self, query: str) -> list[str]:
        norm_q = normalize_text(query)
        toks = tokenize(query)
        extra: list[str] = []
        for group in SYNONYM_GROUPS:
            if any(phrase in norm_q for phrase in group):
                for phrase in group:
                    extra.extend(tokenize(phrase))
        return toks + extra

    def search(
        self,
        query: str,
        floor_code: str | None = None,
        top_k: int = 8,
    ) -> list[dict[str, Any]]:
        q_tokens = self._expand_query_tokens(query)
        norm_q = normalize_text(query)
        n_docs = len(self.exhibits)
        k1 = 1.5
        b = 0.75

        scored: list[tuple[float, dict[str, Any]]] = []
        for idx, ex in enumerate(self.exhibits):
            if floor_code and floor_code != "all" and ex["floor_code"] != floor_code:
                continue

            tf = self._doc_tf[idx]
            dl = len(self._doc_tokens[idx]) or 1
            score = 0.0

            for term in q_tokens:
                if term not in tf:
                    continue
                df = self._df[term]
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                f = tf[term]
                score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / self._avg_len))

            # Exact phrase boost in title or content
            norm_title = normalize_text(f"{ex.get('title_vi', '')} {ex.get('title_en', '')}")
            if len(norm_q) >= 4 and norm_q in norm_title:
                score += 12.0
            elif len(norm_q) >= 6 and norm_q in normalize_text(ex.get("content", "")):
                score += 5.0

            if score > 0:
                scored.append((score, ex))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [ex for _, ex in scored[:top_k]]

    def get_by_ids(self, ids: list[str]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for ex_id in ids:
            key = ex_id.strip().upper()
            if key in self.by_id and key not in seen:
                seen.add(key)
                out.append(self.by_id[key])
        return out

    def get_floor_exhibits(self, floor_code: str, limit: int = 20) -> list[dict[str, Any]]:
        return [ex for ex in self.exhibits if ex["floor_code"] == floor_code][:limit]

    def build_compact_catalog(self, floor_code: str | None = None) -> str:
        """Compact 1-line-per-exhibit index (~2.5k tokens for all 166 items).
        Used for overview questions and Stage-1 visual identification.
        """
        lines: list[str] = []
        for ex in self.exhibits:
            if floor_code and floor_code != "all" and ex["floor_code"] != floor_code:
                continue
            t_vi = ex.get("title_vi", "").replace("\n", " ")[:95]
            t_en = ex.get("title_en", "").replace("\n", " ")[:70]
            en_part = f" | {t_en}" if t_en else ""
            lines.append(f"[{ex['id']}] ({ex['floor_vi']}) {t_vi}{en_part}")
        return "\n".join(lines)

    def format_exhibits_context(self, exhibits: list[dict[str, Any]], max_chars: int = 18000) -> str:
        """Format full details of retrieved exhibits for grounded Gemini answers."""
        chunks: list[str] = []
        used = 0
        for ex in exhibits:
            block = (
                f"=== MÃ HIỆN VẬT: {ex['id']} ===\n"
                f"Khu vực: {ex['floor_vi']} ({ex['floor_en']}) — Chủ đề: {ex['theme_vi']}\n"
                f"Tiêu đề: {ex['title_vi']}\n"
                f"Nội dung tư liệu bảo tàng:\n{ex['content']}\n"
            )
            if used + len(block) > max_chars and chunks:
                break
            chunks.append(block)
            used += len(block)
        return "\n".join(chunks)

    def stats(self) -> dict[str, Any]:
        counts: Counter[str] = Counter(ex["floor_code"] for ex in self.exhibits)
        img_count = sum(len(ex.get("images", [])) for ex in self.exhibits)
        floors = []
        for fl in self.museum["floors"]:
            floors.append({
                **fl,
                "count": counts.get(fl["code"], 0),
            })
        return {
            "museum": self.museum,
            "total_exhibits": len(self.exhibits),
            "total_images": img_count,
            "floors": floors,
        }
