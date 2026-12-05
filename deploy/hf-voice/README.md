---
title: Kairos Voice Worker
emoji: 🎙️
colorFrom: gray
colorTo: red
sdk: docker
app_port: 7860
---

# Kairos 24/7 Voice Brain (Hugging Face Free 16GB Space)

Runs the exact same LiveKit Voice Agent (`jarvis.voice_agent start`) with Silero VAD and LiveKit TurnDetector in a free **16 GB RAM** container—no Render 512 MB OOM limits.

## Required Space Secrets (Settings → Variables and secrets)
- `LIVEKIT_URL`
- `LIVEKIT_API_KEY`
- `LIVEKIT_API_SECRET`
- `SUPABASE_URL`
- `SUPABASE_SECRET_KEY`
- `JARVIS_EXECUTION_MODE=cloud`
- *(Optional)* `JARVIS_STT_MODEL`, `JARVIS_LLM_MODEL`, `JARVIS_TTS_MODEL` (defaults to your existing LiveKit Inference models)
