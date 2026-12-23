"""Transcription et alignement d'une voix par WhisperX (lance avec le Python de outils\\whisperx\\env, pas celui du projet).

Usage : python whisperx_analyse.py <voix.wav 16 kHz mono> <sortie.json> [langue]
Sortie : {"langue", "texte", "segments": [{"texte", "debut", "fin", "mots": [...], "lettres": [{"c", "debut", "fin"}]}]}
Modeles dans outils\\whisperx\\cache\\hf (HF_HOME pose par l'appelant).
"""
import json, sys, wave
import numpy as np


def main():
    source, sortie = sys.argv[1], sys.argv[2]
    langue = sys.argv[3] if len(sys.argv) > 3 else "fr"
    import torch, whisperx
    w = wave.open(source)
    audio = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
    device = "cuda" if torch.cuda.is_available() else "cpu"
    calcul = "float16" if device == "cuda" else "int8"
    modele = whisperx.load_model("large-v3", device, compute_type=calcul, language=langue)
    texte = modele.transcribe(audio, batch_size=16, language=langue)
    aligne_m, meta = whisperx.load_align_model(language_code=langue, device=device)
    res = whisperx.align(texte["segments"], aligne_m, meta, audio, device, return_char_alignments=True)
    out = {"langue": langue, "appareil": device, "texte": " ".join(s.get("text", "").strip() for s in res["segments"]), "segments": []}
    for s in res["segments"]:
        out["segments"].append({
            "texte": s.get("text", ""), "debut": s.get("start"), "fin": s.get("end"),
            "mots": [{"mot": m.get("word"), "debut": m.get("start"), "fin": m.get("end")} for m in s.get("words", [])],
            "lettres": [{"c": c.get("char"), "debut": c.get("start"), "fin": c.get("end")} for c in s.get("chars", [])],
        })
    json.dump(out, open(sortie, "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    main()
