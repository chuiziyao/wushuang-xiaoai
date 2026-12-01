"""功能独立开关：关闭的分支放行给小爱原生（不拦截）。"""

import pytest

from wushuang.dispatcher import Dispatcher


class FakeStorage:
    def __init__(self, settings):
        self.settings = settings

    async def get_setting(self, key, default=None):
        return self.settings.get(key, default)

    async def set_device_config(self, did, cfg):
        pass


class FakeSpeaker:
    did = "d1"
    name = "测试"

    async def tts(self, text):
        pass


class FakeMusic:
    def __init__(self):
        self.calls = []

    async def handle(self, speaker, intent, cfg):
        self.calls.append(intent)


class FakeLLM:
    def __init__(self):
        self.calls = []

    async def ask(self, speaker, keyword, cfg):
        self.calls.append(keyword)


def _disp(settings):
    return Dispatcher(None, FakeStorage(settings), FakeMusic(), FakeLLM())


@pytest.mark.asyncio
async def test_music_off_passes_to_native():
    d = _disp({"feature_music": "false", "feature_llm": "true"})
    await d._handle(FakeSpeaker(), {}, [], "播放歌曲晴天")
    assert d.music.calls == []          # 音乐关闭 → 不拦截
    await d._handle(FakeSpeaker(), {}, [], "下一首")
    assert d.music.calls == []          # 控制类也放行


@pytest.mark.asyncio
async def test_music_on_handles():
    d = _disp({"feature_music": "true", "feature_llm": "true"})
    await d._handle(FakeSpeaker(), {}, [], "播放歌曲晴天")
    assert len(d.music.calls) == 1


@pytest.mark.asyncio
async def test_llm_off_passes_to_native():
    d = _disp({"feature_music": "true", "feature_llm": "false"})
    await d._handle(FakeSpeaker(), {}, None, "请帮我解释量子力学")
    assert d.llm.calls == []


@pytest.mark.asyncio
async def test_llm_on_handles():
    d = _disp({"feature_music": "true", "feature_llm": "true"})
    await d._handle(FakeSpeaker(), {}, None, "请帮我解释量子力学")
    assert len(d.llm.calls) == 1


@pytest.mark.asyncio
async def test_both_off_all_pass():
    d = _disp({"feature_music": "false", "feature_llm": "false"})
    await d._handle(FakeSpeaker(), {}, None, "播放歌曲晴天")
    await d._handle(FakeSpeaker(), {}, None, "请帮我解释量子力学")
    assert d.music.calls == [] and d.llm.calls == []
