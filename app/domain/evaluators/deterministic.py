import re

from app.core.enums import EvaluationStatus
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.evaluators.registry import register_evaluator
from app.domain.schemas.checklist import EvidenceItem, EvaluationOutcome, SuggestedAction


@register_evaluator
class RequiredSectionEvaluator:
    key = "required_section_v1"

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        parameters = context.rule.evaluation.parameters
        required = set(parameters.get("section_type_keys", []))
        present = context.content.section_type_keys()
        missing = sorted(required - present)
        if not missing:
            return EvaluationOutcome(
                status=EvaluationStatus.PASS,
                message="All required section types are present.",
                confidence=1.0,
            )
        return EvaluationOutcome(
            status=EvaluationStatus.FAIL,
            message=f"Missing required section types: {', '.join(missing)}.",
            confidence=1.0,
            evidence=[
                EvidenceItem(
                    type="missing_section",
                    data={"section_type_key": section_type_key},
                )
                for section_type_key in missing
            ],
            suggested_actions=[
                SuggestedAction(
                    action="add_section",
                    rationale=f"Add the required {section_type_key} section.",
                )
                for section_type_key in missing
            ],
        )


@register_evaluator
class ProhibitedPhraseEvaluator:
    key = "prohibited_phrase_v1"

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        if context.section is None:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message="prohibited_phrase_v1 requires a section target.",
            )
        parameters = context.rule.evaluation.parameters
        phrases = parameters.get("phrases", [])
        case_sensitive = bool(parameters.get("case_sensitive", False))
        body = context.section.content_markdown
        haystack = body if case_sensitive else body.casefold()
        matches: list[EvidenceItem] = []
        for phrase in phrases:
            needle = phrase if case_sensitive else str(phrase).casefold()
            start = 0
            while True:
                index = haystack.find(needle, start)
                if index < 0:
                    break
                matches.append(
                    EvidenceItem(
                        type="prohibited_phrase",
                        location={
                            "section_internal_id": context.section.internal_id,
                            "heading_path": context.section.heading_path,
                            "start_line": context.section.start_line,
                            "start": index,
                            "end": index + len(str(phrase)),
                        },
                        data={"phrase": phrase},
                    )
                )
                start = index + max(1, len(needle))
        if not matches:
            return EvaluationOutcome(
                status=EvaluationStatus.PASS,
                message="No prohibited phrases were found.",
                confidence=1.0,
            )
        return EvaluationOutcome(
            status=EvaluationStatus.FAIL,
            message=f"Found {len(matches)} prohibited phrase occurrence(s).",
            confidence=1.0,
            evidence=matches,
            suggested_actions=[
                SuggestedAction(
                    action="replace_wording",
                    target_id=context.section.internal_id,
                    rationale="Replace vague or prohibited wording with an approved alternative.",
                )
            ],
        )


@register_evaluator
class RequiredPhraseEvaluator:
    key = "required_phrase_v1"

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        if context.section is None:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message="required_phrase_v1 requires a section target.",
            )
        parameters = context.rule.evaluation.parameters
        phrases = [str(value) for value in parameters.get("phrases", [])]
        mode = parameters.get("mode", "all")
        body = context.section.content_markdown.casefold()
        found = {phrase: phrase.casefold() in body for phrase in phrases}
        passes = all(found.values()) if mode == "all" else any(found.values())
        if passes:
            return EvaluationOutcome(
                status=EvaluationStatus.PASS,
                message="Required wording is present.",
                confidence=1.0,
                evidence=[
                    EvidenceItem(type="required_phrase", data={"phrase": phrase})
                    for phrase, is_found in found.items()
                    if is_found
                ],
            )
        missing = [phrase for phrase, is_found in found.items() if not is_found]
        return EvaluationOutcome(
            status=EvaluationStatus.FAIL,
            message=f"Required wording is missing: {', '.join(missing)}.",
            confidence=1.0,
            evidence=[
                EvidenceItem(type="missing_required_phrase", data={"phrase": phrase})
                for phrase in missing
            ],
        )


@register_evaluator
class MaxWordsEvaluator:
    key = "max_words_v1"

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        if context.section is None:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message="max_words_v1 requires a section target.",
            )
        maximum = int(context.rule.evaluation.parameters["maximum"])
        word_count = len(re.findall(r"\b\w+[\w'-]*\b", context.section.content_markdown))
        if word_count <= maximum:
            return EvaluationOutcome(
                status=EvaluationStatus.PASS,
                message=f"Section contains {word_count} words; maximum is {maximum}.",
                confidence=1.0,
                metadata={"word_count": word_count, "maximum": maximum},
            )
        return EvaluationOutcome(
            status=EvaluationStatus.FAIL,
            message=f"Section contains {word_count} words and exceeds the {maximum}-word maximum.",
            confidence=1.0,
            metadata={"word_count": word_count, "maximum": maximum},
            suggested_actions=[
                SuggestedAction(
                    action="shorten_section",
                    target_id=context.section.internal_id,
                    rationale=f"Reduce the section by at least {word_count - maximum} words.",
                )
            ],
        )


@register_evaluator
class RegexEvaluator:
    key = "regex_v1"

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        if context.section is None:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message="regex_v1 requires a section target.",
            )
        parameters = context.rule.evaluation.parameters
        pattern = str(parameters["pattern"])
        should_match = bool(parameters.get("should_match", True))
        matches = list(re.finditer(pattern, context.section.content_markdown, flags=re.MULTILINE))
        passes = bool(matches) == should_match
        if passes:
            return EvaluationOutcome(
                status=EvaluationStatus.PASS,
                message="The configured text pattern check passed.",
                confidence=1.0,
            )
        return EvaluationOutcome(
            status=EvaluationStatus.FAIL,
            message="The configured text pattern check failed.",
            confidence=1.0,
            evidence=[
                EvidenceItem(
                    type="regex_match",
                    location={
                        "section_internal_id": context.section.internal_id,
                            "heading_path": context.section.heading_path,
                            "start_line": context.section.start_line,
                        "start": match.start(),
                        "end": match.end(),
                    },
                    data={"text": match.group(0)},
                )
                for match in matches
            ],
        )
