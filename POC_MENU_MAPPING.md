# POC menu mapping

No new sidebar section is required. Tamil and English support extends the existing Patient consultation screens.

| Need | Existing menu | Route | Change |
| --- | --- | --- | --- |
| Dashboard | Dashboard | `/` | Keep consultation counts and recent consultations |
| Start voice consultation | Patient consultation | `/consultation` | Start without a language dropdown. Language is detected from speech or typed answers |
| Voice interview | Patient consultation | `/consultation/:id` | Detect English, Tamil, or mixed speech, show the original transcript, continue in the detected language, and play a spoken reply when a matching hosted voice is available |
| Consultation transcript | Patient consultation | `/consultation/:id/summary` | Show the stored transcript, including Tamil script, with language labels |
| Clinical review summary | Patient consultation | `/consultation/:id/summary` | Keep the English doctor-facing draft beside the original transcript |
| Doctor review | Patient consultation | `/consultation/:id/summary` | Edit, save, regenerate, and mark reviewed |
| Discussion history | Patient consultation | `/consultation` | Keep the existing consultation history list |

Healthcare chat, Voice assistant, Conversation history, Knowledge base, AI providers, Usage, and System settings stay as they are. Speech-to-text, text-to-speech, the interview model, and the summary model remain configured on the existing AI providers screen and through backend environment variables.
