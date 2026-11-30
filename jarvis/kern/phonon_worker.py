# Project FreeJarvis · © Max Kröner · Lizenz: PolyForm Noncommercial 1.0.0 (siehe LICENSE)
"""Phonon worker: runs with the Python of the Phonon venv, not inside Jarvis. Loads the model once and answers the
requests of jarvis/kern/phonon.py over stdin and stdout. It opens no port and writes no file.

    python -I phonon_worker.py <model folder> <voice folder> <threads>

First line after the start: {"ok": true} (model loaded) or {"ok": false, "error": "..."}.
Request: one JSON line {"text": ..., "voice": "anton", "delta": 0.0} (delta = ptts "duration_delta", the speed).
Answer: one JSON line {"ok": true, "bytes": n} followed by n bytes of WAV, or {"ok": false, "error": "..."}.
End of stdin (Jarvis closed the pipe or is gone) ends the worker.
"""
import io
import json
import os
import sys
import wave

VOICES = ("anton", "jette")


def pcm16(samples):
    """float32 samples (numpy array) as 16 bit little endian."""
    import numpy
    return (numpy.clip(samples, -1.0, 1.0) * 32767).astype("<i2").tobytes()


def wav_bytes(frames, rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return buffer.getvalue()


def send(out, head, body=b""):
    out.write(json.dumps(head).encode("ascii") + b"\n" + body)
    out.flush()


def serve(tts, lines, out, convert=pcm16):
    delta = 0.0
    for line in lines:
        try:
            request = json.loads(line.decode("utf-8"))
            if request["delta"] != delta:
                tts.set_conditions({"duration_delta": request["delta"]} if request["delta"] else {})
                delta = request["delta"]
            audio = wav_bytes(convert(tts.synth(request["text"], voice=request["voice"])), tts.sample_rate)
        except Exception as e:                  # one sentence fails, the worker stays
            send(out, {"ok": False, "error": ("%s: %s" % (type(e).__name__, e))[:200]})
            continue
        send(out, {"ok": True, "bytes": len(audio)}, audio)


def main(argv):
    model, voices, threads = argv[0], argv[1], int(argv[2])
    out = os.fdopen(os.dup(1), "wb")            # the protocol gets its own handle ...
    os.dup2(2, 1)                               # ... so that nothing else can write into it
    try:
        import ptts
        ptts.set_num_threads(threads)           # before the model is loaded
        tts = ptts.TTS(model, lang="de", quant="q8_0", device="cpu")
        for name in VOICES:
            path = os.path.join(voices, name + ".safetensors")
            if os.path.isfile(path):
                tts.add_voice(name, path)
    except Exception as e:
        send(out, {"ok": False, "error": ("%s: %s" % (type(e).__name__, e))[:200]})
        return 1
    send(out, {"ok": True})
    serve(tts, sys.stdin.buffer, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
