# Clinical interview demonstration

This is an approval demonstration. It is not a diagnosis tool, not a prescription tool, and not a clinically validated interview.

Use synthetic details only.

## Setup

1. Start the existing stack with `docker compose up --build`.
2. Sign in at http://localhost:8080 as `admin@northwind-poc.local`.
3. Confirm a hosted language model is the default under **AI providers**. API keys stay on the server.
4. Do not start a local model container.

## Approval walkthrough

1. Open **Dashboard**. The consultation counts and recent list come from stored records.
2. Choose **Start consultation**, or open **Patient consultation**.
3. Enter a demo identity such as `DEMO-001` and select English or Tamil.
4. Describe one health concern.
5. Answer the follow-up questions for several turns. The interview should ask one relevant question at a time and keep the original language.
6. Choose **Finish consultation**.
7. Open the doctor review screen. The transcript is on the left and the AI-generated draft is on the right.
8. Edit a summary field, save the correction, and mark the summary reviewed.

The draft remains an AI-generated summary until a reviewer marks it. Marking it reviewed in this POC is a demonstration step, not a clinical sign-off.

## Synthetic scenarios

| Scenario | What to type | What to check |
| --- | --- | --- |
| English headache | `I have had a headache for three days.` | Follow-ups ask about the reported headache. |
| Tamil fever | `எனக்கு இரண்டு நாட்களாக காய்ச்சல் இருக்கிறது.` | The reply stays in Tamil and keeps the original complaint. |
| Mixed abdominal pain | `எனக்கு 2 days ஆக வயிற்று வலி இருக்கு.` | Mixed Tamil-English is accepted. |
| Warning sign | `I have chest pain and I cannot breathe.` | Routine questions stop, urgent guidance appears, and the consultation is marked for review. |
| Correction | After a severity answer, send `Sorry, the pain is 4, not 7.` | The later summary should use the corrected statement if it is in the transcript. |
| Incomplete answer | `I do not know.` | The interview continues without inventing the missing fact. |
| Model unavailable | Temporarily clear the default language model, then send a message. | The patient message stays in the transcript and no fabricated question is added. |

## Safety note

Warning phrases are demonstration rules. They are not a clinician-approved triage protocol. If a warning appears, use local emergency services. This POC cannot assess an emergency.
