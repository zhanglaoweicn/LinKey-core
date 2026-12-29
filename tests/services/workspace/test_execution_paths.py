from deeptutor.services.workspace.execution import logicalize_workspace_text


def test_trace_keeps_nonpath_escapes(tmp_path):
    prefix = tmp_path.resolve().as_posix().replace("/", "\\")
    trace = prefix + r"\outputs\chat\test.py" + r" regex=\d+"
    assert logicalize_workspace_text(trace, tmp_path) == r"outputs/chat/test.py regex=\d+"
