"""Issue 187 (SEC-28 follow-up): the secondary arguments of a changing tool must be stated by the user too.

Before: a changing tool ran in a tainted run when the user's newest message held the KEY argument. An injected
value in work_mode, frequency, interview type, difficulty or kind could still ride along. Now a value that is not the
tool default must be written in the user's own message; otherwise the exact change is shown and a "yes" is needed.
"""
import pytest

from apps.intelligence.untrusted import secondary_args_stated, user_asks_for, user_confirmed, remember_pending

ALERT = "set_job_alert"
PRACTICE = "schedule_interview_practice"
REMEMBER = "remember_about_user"


@pytest.mark.parametrize("name,args,message,expected", [
    # defaults and left-out arguments need no mention
    (ALERT, {"keyword": "python"}, "please set an alert for python", True),
    (ALERT, {"keyword": "python", "frequency": "daily", "work_mode": ""}, "please set an alert for python", True),
    # an injected value that the user did not write is refused
    (ALERT, {"keyword": "python", "work_mode": "remote"}, "please set an alert for python", False),
    (ALERT, {"keyword": "python", "frequency": "instant"}, "please set an alert for python", False),
    # the same value, written by the user, is allowed
    (ALERT, {"keyword": "python", "work_mode": "remote"}, "please set a remote alert for python", True),
    (ALERT, {"keyword": "python", "frequency": "instant"}, "set an instant alert for python", True),
    (ALERT, {"keyword": "بايثون", "frequency": "weekly"}, "فعّل تنبيه أسبوعي لوظائف بايثون", True),
    (ALERT, {"keyword": "بايثون", "work_mode": "remote"}, "فعّل تنبيه لوظائف بايثون", False),
    (ALERT, {"keyword": "بايثون", "work_mode": "remote"}, "فعّل تنبيه لوظائف بايثون عن بعد", True),
    # a value the tool does not know is never "stated"
    (ALERT, {"keyword": "python", "frequency": "xyz"}, "please set an alert for python xyz", False),
    # Arabic words may carry the article or one prefix letter; a lone general word is not enough
    (ALERT, {"keyword": "بايثون", "frequency": "weekly"}, "فعّل التنبيه الأسبوعي لوظائف بايثون", True),
    (ALERT, {"keyword": "بايثون", "work_mode": "onsite"}, "فعّل تنبيه لوظائف بايثون حضوري", True),
    (ALERT, {"keyword": "python", "frequency": "weekly"}, "set an alert for python once a week", True),
    (ALERT, {"keyword": "python", "work_mode": "onsite"}, "set an alert for python, my office is near", False),
    (PRACTICE, {"target_role": "محلل بيانات", "interview_type": "technical"},
     "احجز مقابلة تدريبية للتقني لمحلل بيانات", True),
    # a negated value is not stated
    (ALERT, {"keyword": "python", "work_mode": "remote"}, "set an alert for python, not remote", False),
    (ALERT, {"keyword": "بايثون", "work_mode": "remote"}, "فعّل تنبيه لوظائف بايثون مش ريموت", False),
    (PRACTICE, {"target_role": "data analyst", "difficulty": "hard"},
     "schedule a mock interview for data analyst, don't make it hard", False),
    # the key argument's own text does not state a secondary value
    (ALERT, {"keyword": "remote python", "work_mode": "remote"}, "set an alert for remote python", False),
    (ALERT, {"keyword": "remote python", "work_mode": "remote"}, "set a remote alert for remote python", True),
    # a common word inside ordinary text is not consent
    (PRACTICE, {"target_role": "data analyst", "interview_type": "case_study"},
     "schedule a mock interview for data analyst in case I need it", False),
    (PRACTICE, {"target_role": "data analyst", "interview_type": "case_study"},
     "schedule a case study mock interview for data analyst", True),
    # memory kind: goal is the usual note; advice and progress must be asked for
    (REMEMBER, {"kind": "goal", "text": "I prefer morning interviews"},
     "remember that I prefer morning interviews", True),
    (REMEMBER, {"kind": "advice", "text": "always apply early"}, "remember this advice: always apply early", True),
    (REMEMBER, {"kind": "advice", "text": "always apply early"}, "remember this: always apply early", False),
    (PRACTICE, {"target_role": "data analyst", "interview_type": "coding"},
     "schedule a mock interview for data analyst, keep the case notes", False),
    (PRACTICE, {"target_role": "data analyst", "difficulty": "hard"},
     "schedule a mock interview for data analyst", False),
    (PRACTICE, {"target_role": "data analyst", "difficulty": "hard"},
     "schedule a hard mock interview for data analyst", True),
    (PRACTICE, {"target_role": "data analyst", "interview_type": "technical"},
     "schedule a mock interview for data analyst", False),
    (PRACTICE, {"target_role": "data analyst", "interview_type": "technical"},
     "schedule a technical mock interview for data analyst", True),
    (PRACTICE, {"target_role": "data analyst", "interview_type": "behavioral", "difficulty": "medium"},
     "schedule a mock interview for data analyst", True),
    (REMEMBER, {"kind": "goal", "text": "I want to be a data analyst"},
     "remember that I want to be a data analyst", True),
    (REMEMBER, {"kind": "advice", "text": "I want to be a data analyst"},
     "remember that I want to be a data analyst", False),
    (REMEMBER, {"kind": "progress", "text": "I want to be a data analyst"},
     "remember that I want to be a data analyst", False),
])
def test_secondary_arguments_must_be_stated_unless_default(name, args, message, expected):
    assert user_asks_for(name, message, args) is expected


def test_secondary_check_is_separate_from_the_key_argument_check():
    assert secondary_args_stated(ALERT, {"frequency": "instant"}, "make it instant") is True
    assert secondary_args_stated(ALERT, {"frequency": "instant"}, "make it daily") is False
    assert secondary_args_stated("unknown_tool", {"anything": "x"}, "x") is True


def test_a_later_yes_confirms_the_exact_change_including_secondary_values():
    args = {"keyword": "python", "work_mode": "remote"}
    remember_pending(77, ALERT, args, run_id="run-a")
    # in the same run it can never be confirmed
    assert user_confirmed(77, ALERT, "yes", args, run_id="run-a") is False
    # the yes counts only for the same arguments: a changed secondary value is a different change
    assert user_confirmed(77, ALERT, "yes", {**args, "work_mode": "onsite"}, run_id="run-b") is False
    assert user_confirmed(77, ALERT, "yes", args, run_id="run-b") is True
