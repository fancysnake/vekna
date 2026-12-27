import pytest
from pydantic import BaseModel

from vekna.folio.coding import ApprovalRejectedError, CodingOpts, approved
from vekna.lexicon import Done, Question, UnattendedPromptError, step
from vekna.trial import Trial


class Issue(BaseModel):
    number: int


class Plan(BaseModel):
    text: str


@step
async def plan(issue: Issue) -> Done[Plan]:
    agreed = await approved(
        f"plan issue {issue.number}", key="plan", opts=CodingOpts(model="opus")
    )
    return Done(Plan(text=agreed.text))


class TestApproved:
    @staticmethod
    def test_approve_returns_the_first_proposal(trial: Trial) -> None:
        trial.coding.replies("three steps")
        trial.decide.answers(answer="approve")

        transition = trial.walk(plan, Issue(number=7))

        assert transition == Done(Plan(text="three steps"))
        assert trial.coding.prompts == ["plan issue 7"]
        assert trial.decide.asked == [
            Question(prompt="three steps", options=("approve", "reject"), free=True)
        ]

    @staticmethod
    def test_any_other_reply_goes_back_to_the_agent_on_the_same_thread(
        trial: Trial,
    ) -> None:
        trial.coding.replies("three steps")
        trial.coding.replies("two steps")
        trial.decide.answers(answer="drop the third step")
        trial.decide.answers(answer="approve")

        transition = trial.walk(plan, Issue(number=7))

        assert transition == Done(Plan(text="two steps"))
        assert trial.coding.prompts == ["plan issue 7", "drop the third step"]
        assert [call.resume for call in trial.coding.calls] == [None, "s1"]
        assert [call.model for call in trial.coding.calls] == ["opus", "opus"]
        assert trial.decide.prompts == ["three steps", "two steps"]

    @staticmethod
    def test_reject_raises_and_the_agent_is_not_called_again(trial: Trial) -> None:
        trial.coding.replies("three steps")
        trial.decide.answers(answer="reject")

        with pytest.raises(ApprovalRejectedError, match=r"rejected.*'plan'"):
            trial.walk(plan, Issue(number=7))

        assert trial.coding.prompts == ["plan issue 7"]
        assert trial.decide.prompts == ["three steps"]

    @staticmethod
    def test_an_unattended_cast_refuses_to_ask(trial: Trial) -> None:
        trial.decide.attended = False
        trial.coding.replies("three steps")

        with pytest.raises(UnattendedPromptError, match="three steps"):
            trial.walk(plan, Issue(number=7))

        assert trial.coding.prompts == ["plan issue 7"]
