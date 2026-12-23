"""Quy tắc an toàn nghiệp vụ dùng chung trong prompt của mọi AI, và AI tùy chọn không làm hỏng lõi."""
import builtins
import importlib
import sys

import chat.advisor as advisor
import chat.number_guard as number_guard
import chat.rm_chatbot as rm_chatbot
import chat.sme_chatbot as sme_chatbot


def test_policy_in_every_prompt():
    for text in (sme_chatbot.SME_STYLE, rm_chatbot.STYLE, advisor.PROMPT):
        assert number_guard.CHAT_POLICY in text
    assert 'co_phuong_an_an_toan' in number_guard.CHAT_POLICY
    assert 'chưa xác minh' in number_guard.CHAT_POLICY


def test_rm_llm_data_always_has_safety_conclusion(monkeypatch):
    sent = {}

    def fake_model(prompt):
        sent['prompt'] = prompt
        return {'tra_loi': 'x'}

    monkeypatch.setattr(rm_chatbot, '_call_model', fake_model)
    mods = {'rm-cashflow': {'data_keys': ['cashflow'], 'body': ''}}
    snap = {'cashflow': {'a': 1}, 'ket_luan_an_toan': 'chua_co_phuong_an_an_toan', 'ranking': []}
    try:
        rm_chatbot._llm_answer('hỏi', None, snap, ['rm-cashflow'], mods)
    except ValueError:
        pass  # đầu ra giả bị từ chối, chỉ cần xem prompt
    assert 'chua_co_phuong_an_an_toan' in sent['prompt']


def test_advisor_loads_without_google_genai(monkeypatch):
    real_import = builtins.__import__

    def blocked(name, *a, **k):
        if name.startswith('google') or name == 'dotenv':
            raise ImportError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, '__import__', blocked)
    monkeypatch.setenv('GEMINI_API_KEY', 'x')
    saved = sys.modules.pop('chat.advisor', None)
    try:
        mod = importlib.import_module('chat.advisor')
        try:
            mod._call_model('hi')
            raised = None
        except mod.MissingApiKey as exc:
            raised = exc
        assert raised is not None
    finally:
        if saved is not None:
            sys.modules['chat.advisor'] = saved
        else:
            sys.modules.pop('chat.advisor', None)
