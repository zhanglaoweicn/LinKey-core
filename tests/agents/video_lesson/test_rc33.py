import pytest
from deeptutor.services.voice.speech_text import verbalize_latex_for_speech
from deeptutor.services.teaching_policy import resolve_subject


@pytest.mark.parametrize("src,expected",[
    (r"$\sqrt{49}$","根号49"),(r"$\sqrt[3]{27}$","27的立方根"),
    (r"角度 $60^{\circ}$","60度"),(r"折扣 $12.5\%$","百分之12.5"),
    ("气温−12.5°C","零下12.5摄氏度"),("从3℃降到-2℃","零下2摄氏度"),
    ("室温 15-20℃","15至20摄氏度"),("求√25","根号25"),("速度 5-6 m/s","5至6米每秒"),("计算 $15-20$","15减20"),
    (r"$\sqrt{a^2+b^2}$","a的平方加b的平方"),
])
def test_chinese(src,expected):
    result=verbalize_latex_for_speech(src,language="zh")
    assert expected in "".join(result.split())


def test_english_math():
    result=verbalize_latex_for_speech(r"$\sqrt{4}$, $30^\circ$, $8\%$",language="en")
    assert all(x in result for x in ("square root","degrees","percent"))


@pytest.mark.parametrize("q,subject",[
    ("物理题：长方形金属板受到的压强","physics"),
    ("长方形的周长如何计算","math"),
    ("声音在水中如何传播","physics"),
    ("这段说明文的对象是什么","chinese"),
    ("分析河流流向与地势的关系","geography"),
    ("维护隐私权有哪些做法","politics"),
    ("等位基因的含义","biology"),
    ("金属锈蚀","chemistry"),
    ("商鞅变法的背景","history"),
    ("这件事之前发生了另一件事","general"),
])
def test_subject(q,subject):
    assert resolve_subject(q)==subject
    assert resolve_subject(q,subject_hint="english")=="english"


@pytest.mark.parametrize("rate",[8000,16000,22050,24000,44100,48000])
def test_wav_duration_uses_native_clock(rate):
    import wave,io
    from deeptutor.agents.video_lesson.audio_qc import analyze_audio
    data=io.BytesIO()
    with wave.open(data,"wb") as w:
        w.setparams((2,2,rate,0,"NONE",""))
        w.writeframes(bytes(rate*4))
    assert analyze_audio(data.getvalue()).seconds==pytest.approx(1)
