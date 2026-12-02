import threading

from app.common import background


def test_answers_arrive_on_the_gui_thread(qtbot):
    gui = threading.get_ident()
    answers = []
    for n in range(30):
        background.run(lambda n=n: (n, threading.get_ident()), lambda result, error: answers.append(
            (result, error, threading.get_ident())))
    qtbot.waitUntil(lambda: len(answers) == 30, timeout=5000)
    assert sorted(result[0] for result, _error, _thread in answers) == list(range(30))
    assert all(error is None and result[1] != gui and thread == gui for result, error, thread in answers)
    assert background.pending() == 0


def test_an_error_is_handed_to_the_caller(qtbot):
    answers = []

    def work():
        raise ValueError("nope")
    background.run(work, lambda result, error: answers.append((result, error)))
    qtbot.waitUntil(lambda: bool(answers), timeout=5000)
    assert answers[0][0] is None and isinstance(answers[0][1], ValueError)


def test_a_caller_that_is_gone_does_not_break_later_answers(qtbot):
    answers = []

    def gone(_result, _error):
        raise RuntimeError("Internal C++ object already deleted.")
    background.run(lambda: 1, gone)
    background.run(lambda: 2, lambda result, _error: answers.append(result))
    qtbot.waitUntil(lambda: answers == [2], timeout=5000)
