import re
from typing import Any, Dict, List, Optional, Set, Tuple

from amt2abc.compiler.graph import AMTGraph
from amt2abc.compiler.matcher import GraphMatcher
from amt2abc.compiler.validator import ABLValidator
from amt2abc.models.abc import ABC
from amt2abc.models.abl import ABL, ABLStep
from amt2abc.models.amt import AMT
from amt2abc.parser.abc_parser import ABCParser
from amt2abc.parser.amt_parser import AMTParser
from amt2abc.parser.gs_parser import GSParser

_STEP_STOPWORDS = frozenset(
    {
        "the",
        "a",
        "an",
        "and",
        "or",
        "to",
        "via",
        "for",
        "of",
        "in",
        "on",
        "per",
        "with",
        "by",
        "from",
        "against",
        "through",
        "at",
        "into",
        "over",
        "under",
        "then",
        "its",
        "abc",
        "abcs",
        "amt",
        "amts",
        "graph",
    }
)


class CompilerPipeline:
    def __init__(
        self,
        amt_dir: str = "data/amt",
        abc_dir: str = "data/abc",
    ) -> None:
        self.amts = AMTParser(amt_dir).load_all()
        self.graph = AMTGraph()
        self.graph.build(self.amts)
        self.matcher = GraphMatcher(self.amts, self.graph)
        self.abcs: List[ABC] = ABCParser(abc_dir).load_all()
        self._abc_index = self._index_abcs(self.abcs)

    def _index_abcs(self, abcs: List[ABC]) -> Dict[str, List[ABC]]:
        index: Dict[str, List[ABC]] = {}
        for abc in abcs:
            for amt_id in abc.source_amts:
                index.setdefault(amt_id, []).append(abc)
        return index

    def _recommend_abcs(
        self, matched: List[Tuple[AMT, float]]
    ) -> List[Dict[str, Any]]:
        amt_score = {amt.id: score for amt, score in matched}
        agg: Dict[str, Dict[str, Any]] = {}
        for amt_id, score in amt_score.items():
            for abc in self._abc_index.get(amt_id, []):
                entry = agg.setdefault(
                    abc.id,
                    {
                        "id": abc.id,
                        "name": abc.name,
                        "category": abc.category,
                        "industry": abc.industry,
                        "source_amts": [],
                        "score": 0.0,
                        "matched_amts": 0,
                    },
                )
                entry["source_amts"].append(amt_id)
                entry["score"] += score
                entry["matched_amts"] += 1
        recommended = sorted(
            agg.values(), key=lambda x: (-x["score"], x["id"])
        )
        for entry in recommended:
            entry["source_amts"].sort()
            entry["score"] = round(entry["score"], 3)
            entry["avg_amt_score"] = round(
                entry["score"] / max(entry["matched_amts"], 1), 3
            )
        return recommended

    def compile(self, goal_text: str) -> Dict[str, Any]:
        goal = GSParser().parse_text(goal_text)
        matches = self.matcher.match(goal)
        subgraph = self.matcher.influencing_subgraph(goal)
        recommended = self._recommend_abcs(matches)
        return {
            "goal": goal_text,
            "target_variable": goal.target_variable,
            "desired_direction": goal.desired_direction,
            "matched_amts": [
                {"id": amt.id, "name": amt.name, "score": round(s, 3)}
                for amt, s in matches
            ],
            "influencing_subgraph": subgraph,
            "recommended_abcs": recommended,
        }

    @staticmethod
    def _tokenize(text: str) -> Set[str]:
        return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t}

    def _step_keywords(self, step: ABLStep) -> List[str]:
        text = f"{step.name} {step.description}"
        tokens = self._tokenize(text)
        return sorted(
            t for t in tokens if len(t) >= 3 and t not in _STEP_STOPWORDS and not t.isdigit()
        )

    def _amt_keywords(self, amt: AMT) -> Set[str]:
        tokens: Set[str] = set()
        for tag in amt.tags:
            tokens |= self._tokenize(tag)
        for triplet in amt.triplets:
            tokens |= self._tokenize(triplet.cause)
            tokens |= self._tokenize(triplet.effect)
        tokens |= self._tokenize(amt.name)
        tokens |= self._tokenize(amt.name_en)
        return tokens

    @staticmethod
    def _stage_match(amt: AMT, stage: Optional[str]) -> bool:
        if not stage or amt.secp is None:
            return False
        if stage == "S":
            return bool(amt.secp.S.subject or amt.secp.S.attributes)
        if stage == "E":
            return bool(amt.secp.E)
        if stage == "C":
            return bool(amt.secp.C)
        if stage == "P":
            return bool(amt.secp.P)
        return False

    def _match_step(self, step: ABLStep) -> Dict[str, Any]:
        keywords = self._step_keywords(step)
        scored: List[Tuple[int, AMT, List[str]]] = []
        for amt in self.amts:
            tokens = self._amt_keywords(amt)
            hits = [k for k in keywords if k in tokens]
            if hits:
                scored.append((len(hits), amt, hits))
        scored.sort(key=lambda item: (-item[0], item[1].id))
        matched_amts: List[Dict[str, Any]] = []
        matched_abc_ids: Dict[str, Dict[str, Any]] = {}
        for _, amt, hits in scored:
            matched_amts.append(
                {
                    "id": amt.id,
                    "name": amt.name,
                    "keyword_hits": hits,
                    "stage_match": self._stage_match(amt, step.secp_stage),
                }
            )
            for abc in self._abc_index.get(amt.id, []):
                entry = matched_abc_ids.setdefault(
                    abc.id,
                    {
                        "id": abc.id,
                        "name": abc.name,
                        "category": abc.category,
                        "via_amts": [],
                    },
                )
                entry["via_amts"].append(amt.id)
        matched_abcs = sorted(matched_abc_ids.values(), key=lambda x: x["id"])
        return {
            "step": step.name,
            "actor": step.actor,
            "secp_stage": step.secp_stage,
            "keywords": keywords,
            "matched_amts": matched_amts,
            "matched_abcs": matched_abcs,
            "status": "covered" if matched_abcs else "gap",
        }

    def _build_step_plan(self, abl: ABL) -> List[Dict[str, Any]]:
        return [self._match_step(step) for step in abl.steps]

    def compile_abl(self, abl: ABL) -> Dict[str, Any]:
        """Compile an Atomic Business Loop through its embedded goal."""
        result = self.compile(abl.goal.text)
        result["step_plan"] = self._build_step_plan(abl)
        validation = ABLValidator().validate(abl)
        result["abl"] = {
            "id": abl.id,
            "name": abl.name,
            "domain": abl.domain,
            "steps": len(abl.steps),
            "kpis": [k.name for k in abl.kpis],
            "validation": {
                "valid": validation.is_valid,
                "errors": len(validation.errors),
                "warnings": len(validation.warnings),
            },
        }
        return result
