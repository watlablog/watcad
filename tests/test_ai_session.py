from watcad.ai.session import ChatSession, Turn


def test_limit_history_by_complete_pairs_and_keep_visible_log():
    chat = ChatSession().current
    chat.turns = [Turn(f"質問{i}", f"回答{i}", "Completed") for i in range(8)]
    chat.turns.extend([Turn("retry", "partial", "Stopped"), Turn("error", "", "Failed")])
    messages = chat.context()
    assert len(messages) == 12 and len(chat.turns) == 10
    assert messages[:2] == [{"role": "user", "content": "質問2"},
                             {"role": "assistant", "content": "回答2"}]
    assert messages[-1]["content"] == "回答7"
    chat.turns.append(Turn("長", "あ" * 11999, "Completed"))
    assert len(chat.context()) == 2
    chat.turns[-1].answer += "。"
    assert chat.context() == []


def test_new_chat_and_clear_preserve_other_chats_and_usage():
    session = ChatSession()
    first = session.current
    first.draft = "図面"
    session.new_chat()
    assert session.index == 1 and not session.current.draft
    session.current.turns.append(Turn("text"))
    session.usage.record({"usage": {"total_tokens": 8}}, 1)
    session.clear()
    assert not session.current.turns and session.usage.total == 8
    assert session.chats[0] is first and first.draft == "図面"
