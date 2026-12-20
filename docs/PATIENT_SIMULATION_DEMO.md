# AI Patient Simulation demonstration

This module is a clinical training exercise. The signed-in user is the doctor. The hosted chat model answers as a simulated patient. It is not a diagnosis system, and the sample cases are fictional.

## Setup

1. Start the application with Docker Compose.
2. Sign in as the administrator.
3. Open **AI providers** and confirm a default hosted LLM is enabled with an API key. The simulation uses that default chat model. It does not start a local model and it does not switch to another model if the call fails.
4. Enable the default text-to-speech provider so patient replies are spoken. Enable speech-to-text if you also want to ask questions by voice.

Simulation reply settings live in the environment:

- `PATIENT_SIMULATION_TEMPERATURE`
- `PATIENT_SIMULATION_MAX_TOKENS`
- `PATIENT_SIMULATION_TIMEOUT_SECONDS`
- `PATIENT_SIMULATION_MAX_RETRIES`
- `PATIENT_SIMULATION_RETRY_BACKOFF_SECONDS`
- `PATIENT_SIMULATION_HISTORY_MESSAGES`

## Walkthrough

1. Open **AI Patient Simulation**.
2. Review the sample cases. Each card shows the case title, difficulty, patient age, patient gender, and a short scenario. Hidden case details are not shown.
3. Choose **Start simulation** on a case such as Common cold.
4. Choose **Start consultation**.
5. Ask: `What brings you to the hospital today?`
6. Continue with focused questions such as breathing difficulty, other medical conditions, and chest pain.
7. The patient should answer in the first person, stay consistent, and share only what you asked. The reply is shown as text and spoken aloud.
8. Optional: use **Ask by voice** if speech-to-text is configured.
9. Choose **End consultation** when you have finished. Choose **Reset simulation** to clear the conversation and practise the same case again.

## What the doctor should not see

The consultation screens and APIs do not show the hidden case context, expected diagnosis, evaluation rubric, or system prompt.

## Future extensions

The stored case and session records already leave room for Tamil and English simulation, scoring, diagnosis review after the visit, administrator case authoring, specialty filters, and transcript export. Those features are not part of this POC.
