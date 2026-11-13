"""Deterministic PyTorch scenario; no network calls in mock mode."""

URLS = ["https://docs.pytorch.org/tutorials/beginner/basics/intro.html", "https://discuss.pytorch.org/t/beginner-shape-errors/123", "https://example.org/ml-study-failures"]

FOOTPRINT = {"items": [
    {"number": 1, "content": "출근 전 30분과 일요일 오후 가능", "evidence_dates": ["2026-11-13"]},
    {"number": 2, "content": "파이썬 기초는 있고 ML 강의는 수학 때문에 2강에서 중단", "evidence_dates": ["2026-11-13"]}],
    "anonymous_question_draft": ["파이썬 기초를 아는 ML 초보가 2주 동안 PyTorch로 MNIST를 실행하려면 어떤 순서가 좋은가?", "텐서 shape 오류와 CUDA 설치에서 막히는 초보의 대안은?"],
    "omitted_information": ["실명", "직장", "정확한 생활 일정"]}

RESEARCH = {"items": [
    {"number": 1, "content": "공식 Learn the Basics 튜토리얼은 텐서와 데이터부터 시작", "url": URLS[0], "source_type": "공식", "published_at": "작성시기 확인 불가", "quote": "Learn the Basics"},
    {"number": 2, "content": "초보자는 텐서 shape 오류에서 막히기 쉽다", "url": URLS[1], "source_type": "후기", "published_at": "작성시기 확인 불가", "quote": "shape mismatch"},
    {"number": 3, "content": "수학부터 하다 포기하거나 CUDA 설치에 시간을 쓰는 사례가 있다", "url": URLS[2], "source_type": "후기", "published_at": "작성시기 확인 불가", "quote": "I stopped at lesson two"}],
    "failure_cases": [{"content": "수학 선행에 매달려 중단", "evidence_refs": ["R3"]},
                      {"content": "CUDA 설치에 하루를 소모", "evidence_refs": ["R3"]}], "sample_count": 3}

V1 = {"version": 1, "goal": "PyTorch 기초 학습", "weeks": [
    {"week": 1, "items": [{"id": "w1a", "content": "수학 복습부터 시작", "evidence_refs": ["F2"]}, {"id": "w1b", "content": "로컬 CUDA 설치", "evidence_refs": ["R3"]}]},
    {"week": 2, "items": [{"id": "w2a", "content": "주 5일 코딩", "evidence_refs": ["F1"]}]}]}
PENS_P = {"items": [
    {"id": "P1", "reviewer": "현실 검토자", "target_item_id": "w1a", "criticism": "수학 때문에 이전에 중단했으니 코드부터", "evidence_refs": ["F2"]},
    {"id": "P2", "reviewer": "현실 검토자", "target_item_id": "w2a", "criticism": "가능 시간에 맞춰 주 3일과 일요일로", "evidence_refs": ["F1"]}]}
PENS_E = {"items": [
    {"id": "E1", "reviewer": "경험 검토자", "target_item_id": "w1b", "criticism": "설치보다 Colab으로 시작", "evidence_refs": ["R3"]},
    {"id": "E2", "reviewer": "경험 검토자", "target_item_id": "w1a", "criticism": "텐서 shape 연습을 일찍 추가", "evidence_refs": ["R2"]}]}
V2 = {"version": 2, "goal": "2주 뒤 MNIST 실행", "weeks": [
    {"week": 1, "items": [{"id": "w1a", "content": "Colab에서 텐서 만들기·shape 바꾸기·연산, 주 3일", "evidence_refs": ["F1", "F2", "R1", "R2", "R3"], "applied_red_pens": ["P1", "P2", "E1", "E2"]}]},
    {"week": 2, "items": [{"id": "w2a", "content": "일요일 오후에 MNIST 튜토리얼 실행", "evidence_refs": ["F1", "R1"], "applied_red_pens": ["P2"]}]}]}

BASELINE = {"initial_plan": V1, "self_review": ["수학 복습과 CUDA 설치에 시간이 많이 들 수 있다", "주 5일은 가능한 시간보다 많다"],
            "revised_plan": {"version": 2, "goal": "2주 뒤 PyTorch 튜토리얼 실행", "weeks": [
                {"week": 1, "items": [{"id": "b1", "content": "Colab에서 텐서 튜토리얼 따라하기", "evidence_refs": ["F2", "R1", "R3"]}]},
                {"week": 2, "items": [{"id": "b2", "content": "일요일에 MNIST 실행 시도", "evidence_refs": ["F1", "R1"]}]}]}}

TASKS = {"week": 1, "tasks": [
    {"id": "t1", "week": 1, "day": "월요일", "work": "텐서 만들기", "criterion_type": "test", "criterion_value": "pytest 통과", "practice_file": "exercise_01.py", "test_file": "test_exercise_01.py"},
    {"id": "t2", "week": 1, "day": "수요일", "work": "shape 바꾸기", "criterion_type": "test", "criterion_value": "pytest 통과", "practice_file": "exercise_02.py", "test_file": "test_exercise_02.py"},
    {"id": "t3", "week": 1, "day": "금요일", "work": "텐서 연산", "criterion_type": "test", "criterion_value": "pytest 통과", "practice_file": "exercise_03.py", "test_file": "test_exercise_03.py"}]}

EXERCISES = {
    "t1": ("def make_tensor():\n    # TODO: return [1, 2, 3]\n    raise NotImplementedError\n", "from exercise_01 import make_tensor\n\ndef test_make_tensor():\n    assert make_tensor() == [1, 2, 3]\n"),
    "t2": ("def reshape(values):\n    # TODO: return two rows of two values\n    raise NotImplementedError\n", "from exercise_02 import reshape\n\ndef test_reshape():\n    assert reshape([1, 2, 3, 4]) == [[1, 2], [3, 4]]\n"),
    "t3": ("def add_tensors(left, right):\n    # TODO: add elementwise\n    raise NotImplementedError\n", "from exercise_03 import add_tensors\n\ndef test_add_tensors():\n    assert add_tensors([1, 2], [3, 4]) == [4, 6]\n"),
}
ANSWER = {
    "t1": "def make_tensor():\n    return [1, 2, 3]\n",
    "t2": "def reshape(values):\n    return [values[:2], values[2:]]\n",
    "t3": "def add_tensors(left, right):\n    return [a + b for a, b in zip(left, right)]\n",
}

NEXT_PLAN = {"version": 1, "goal": "다음 2주에 MNIST 예제를 변형해 실행", "weeks": [
    {"week": 3, "items": [{"id": "next3", "content": "지난 과제 결과를 확인하고 MNIST 예제 다시 실행", "evidence_refs": ["F3", "R1"]}]},
    {"week": 4, "items": [{"id": "next4", "content": "텐서 shape를 바꾸며 MNIST 예제 변형", "evidence_refs": ["R1", "R2"]}]}]}
