"""Seeded synthetic cases for AI Patient Simulation.

Visible fields are safe to show the doctor. Hidden context, persona,
expected diagnosis, and the evaluation rubric stay on the server and are
sent only to the hosted model.
"""

from __future__ import annotations

SAMPLE_CASES: list[dict] = [
    {
        "case_name": "Common cold",
        "difficulty_level": "Beginner",
        "patient_name": "Meera Shah",
        "patient_age": 28,
        "patient_gender": "Female",
        "visible_description": "A young adult who booked a same-day visit after feeling unwell for a few days.",
        "specialty": "general",
        "language": "en",
        "patient_persona": (
            "Speaks simply, a little tired, and answers only what is asked. "
            "Uses everyday words such as blocked nose and sore throat. Does not use medical labels."
        ),
        "hidden_case_context": {
            "symptoms": "Runny nose, blocked nose, mild sore throat, sneezing, and a low-grade fever that comes and goes.",
            "symptom_duration": "Three days. Started with a scratchy throat, then the nose became blocked.",
            "medical_history": "No long-term illnesses. Had a similar cold last winter that settled in about a week.",
            "medication_history": "Took paracetamol twice yesterday. No regular medicines.",
            "allergies": "No known drug allergies.",
            "family_history": "Parents are well. No family history of asthma.",
            "lifestyle": "Office worker. Does not smoke. Occasional wine on weekends. Sleep has been poorer because of the blocked nose.",
            "known_to_patient": "Feels feverish, nose is blocked, throat hurts, and energy is low. Coworker had a cold last week.",
            "unknown_to_patient": "Does not know a diagnosis. Has not had a swab or blood test.",
            "opening_if_asked": "I've been feeling under the weather for three days. My nose is blocked and my throat is sore.",
            "negative_findings_if_asked": "No breathing difficulty, no chest pain, no rash, eating and drinking normally.",
        },
        "expected_diagnosis": "Viral upper respiratory tract infection (common cold)",
        "evaluation_rubric": (
            "Doctor should ask onset, associated cold symptoms, fever, breathing, red flags, medicines, and allergies. "
            "A complete history of a self-limited viral cold is expected."
        ),
    },
    {
        "case_name": "COVID-like respiratory symptoms",
        "difficulty_level": "Intermediate",
        "patient_name": "Arjun Nair",
        "patient_age": 41,
        "patient_gender": "Male",
        "visible_description": "A working adult who came in after several days of fever and feeling wiped out.",
        "specialty": "general",
        "language": "en",
        "patient_persona": (
            "Worried but polite. Mentions work and family only if asked. "
            "Does not name COVID unless the doctor asks what he is concerned about."
        ),
        "hidden_case_context": {
            "symptoms": "Fever, dry cough, marked tiredness, body ache, and loss of taste and smell since yesterday. Mild headache.",
            "symptom_duration": "Four days. Fever started first, then cough and body ache. Taste and smell dropped yesterday.",
            "medical_history": "Mild asthma as a teenager, no inhaler now. No diabetes or heart disease.",
            "medication_history": "Paracetamol for fever. No regular medicines.",
            "allergies": "No known drug allergies.",
            "family_history": "Father has high blood pressure. Mother is well.",
            "lifestyle": "Does not smoke. Works in a busy warehouse. Lives with spouse and two school-age children. One child had a fever last week.",
            "known_to_patient": "Fever, cough, tiredness, body ache, and food tasting bland. Heard colleagues talking about a viral illness going around.",
            "unknown_to_patient": "Has not taken a COVID test. Does not know oxygen levels or a diagnosis.",
            "opening_if_asked": "I've had a fever and cough for four days, and I feel completely drained.",
            "negative_findings_if_asked": "No severe breathlessness at rest. Can walk around the house. No chest pain. No vomiting.",
        },
        "expected_diagnosis": "COVID-19-like viral respiratory illness",
        "evaluation_rubric": (
            "Doctor should ask fever pattern, cough, smell or taste, breathlessness, sick contacts, "
            "and risk factors. Testing and isolation questions are appropriate."
        ),
    },
    {
        "case_name": "Pneumonia",
        "difficulty_level": "Intermediate",
        "patient_name": "Lakshmi Iyer",
        "patient_age": 67,
        "patient_gender": "Female",
        "visible_description": "An older adult brought in by family because a cough and fever have not settled.",
        "specialty": "respiratory",
        "language": "en",
        "patient_persona": (
            "Soft-spoken and a little breathless when talking for long. "
            "Needs short questions. Does not volunteer the rusty sputum unless asked about the cough."
        ),
        "hidden_case_context": {
            "symptoms": "Fever with chills, cough with thick yellow-green sputum, right-sided chest discomfort when coughing, and breathlessness on walking to the kitchen.",
            "symptom_duration": "Five days. Started as a cold, then fever and coloured sputum from day three.",
            "medical_history": "Type 2 diabetes for 12 years. High blood pressure. No previous pneumonia.",
            "medication_history": "Metformin 500 mg twice daily. Amlodipine 5 mg daily. Missed two metformin doses because of poor appetite.",
            "allergies": "Penicillin caused a rash as a child.",
            "family_history": "Mother had diabetes. Father died of a heart attack in his seventies.",
            "lifestyle": "Retired teacher. Lives with daughter. Does not smoke. Walks slowly in the park most mornings until this week.",
            "known_to_patient": "Fever, cough with coloured phlegm, and getting winded easily. Daughter noticed she is more confused in the evening.",
            "unknown_to_patient": "Has not had a chest X-ray. Does not know oxygen level or a diagnosis.",
            "opening_if_asked": "I've had a fever and a bad cough for five days, and I get breathless just walking in the house.",
            "negative_findings_if_asked": "No coughing of blood. No calf swelling. No sudden collapse.",
        },
        "expected_diagnosis": "Community-acquired pneumonia",
        "evaluation_rubric": (
            "Doctor should ask cough character, fever, breathlessness, chest pain, diabetes control, "
            "penicillin allergy, and red flags. Severity and allergy history matter."
        ),
    },
    {
        "case_name": "Diabetes mellitus",
        "difficulty_level": "Beginner",
        "patient_name": "Ravi Menon",
        "patient_age": 52,
        "patient_gender": "Male",
        "visible_description": "A middle-aged adult attending because of increasing thirst and tiredness over recent weeks.",
        "specialty": "endocrine",
        "language": "en",
        "patient_persona": (
            "Practical and slightly embarrassed about weight and diet. "
            "Will mention thirst and night-time urination if asked what has changed. Does not say diabetes unless asked about known conditions."
        ),
        "hidden_case_context": {
            "symptoms": "Increased thirst, passing urine often including twice at night, tiredness, and blurred vision when reading. Unintentional weight loss of about 4 kg.",
            "symptom_duration": "About six weeks. Worse in the last two weeks.",
            "medical_history": "Told five years ago that blood sugar was 'a bit high' but did not start medicine. No known heart disease.",
            "medication_history": "No regular diabetes medicine. Occasional ibuprofen for knee pain.",
            "allergies": "No known drug allergies.",
            "family_history": "Mother and older brother have type 2 diabetes.",
            "lifestyle": "Desk job. Walks little. Eats rice twice a day and sweet tea. Does not smoke. Sleeps poorly because of night-time urination.",
            "known_to_patient": "Always thirsty, visiting the toilet often, and more tired at work. Clothes feel looser.",
            "unknown_to_patient": "Has not had a recent sugar test. Does not know an HbA1c value.",
            "opening_if_asked": "I've been very thirsty and tired for a few weeks, and I'm getting up at night to pass urine.",
            "negative_findings_if_asked": "No vomiting, no abdominal pain, no confusion, no foot ulcers.",
        },
        "expected_diagnosis": "Type 2 diabetes mellitus, previously not treated",
        "evaluation_rubric": (
            "Doctor should ask thirst, urination, weight, vision, family history, diet, and previous sugar results. "
            "Red-flag questions for very high sugar are appropriate."
        ),
    },
    {
        "case_name": "Hypertension",
        "difficulty_level": "Beginner",
        "patient_name": "Anita Rao",
        "patient_age": 58,
        "patient_gender": "Female",
        "visible_description": "An adult attending after a workplace check found a high blood pressure reading.",
        "specialty": "cardiology",
        "language": "en",
        "patient_persona": (
            "Calm and factual. Feels mostly well and may say there is nothing wrong unless asked about the workplace check. "
            "Does not quote blood pressure numbers unless asked."
        ),
        "hidden_case_context": {
            "symptoms": "Usually no symptoms. Occasional morning headache and a whooshing feeling in the ears after salty meals. No chest pain.",
            "symptom_duration": "Workplace reading last week. Morning headaches on and off for two months.",
            "medical_history": "Told three years ago that blood pressure was high. Stopped the tablet after a few months because she felt well. No diabetes. No kidney disease that she knows of.",
            "medication_history": "Previously took amlodipine. Currently no regular tablets. Uses pain gel for knees.",
            "allergies": "No known drug allergies.",
            "family_history": "Father had high blood pressure and a stroke at 70. Mother has diabetes.",
            "lifestyle": "Adds extra salt. Eats pickles daily. Walks 10 minutes most days. Does not smoke. Two cups of filter coffee. Sleeps 6 hours.",
            "known_to_patient": "Nurse at work said the reading was high, around 168 over 98. Feels mostly fine.",
            "unknown_to_patient": "Does not know today's blood pressure, kidney tests, or a confirmed diagnosis from this visit.",
            "opening_if_asked": "The nurse at work checked my blood pressure and said it was high. I feel mostly all right.",
            "negative_findings_if_asked": "No chest pain, no sudden weakness, no severe headache, no vision loss.",
        },
        "expected_diagnosis": "Hypertension, previously treated then stopped",
        "evaluation_rubric": (
            "Doctor should ask previous readings, medicines stopped, headaches, chest pain, stroke symptoms, "
            "salt, smoking, and family history."
        ),
    },
    {
        "case_name": "Migraine",
        "difficulty_level": "Intermediate",
        "patient_name": "Priya Krishnan",
        "patient_age": 34,
        "patient_gender": "Female",
        "visible_description": "An adult attending because of repeated severe headaches that interrupt work.",
        "specialty": "neurology",
        "language": "en",
        "patient_persona": (
            "Clear and a bit anxious about missing work. Describes pain in everyday language. "
            "Mentions light sensitivity only if asked about other symptoms with the headache."
        ),
        "hidden_case_context": {
            "symptoms": "One-sided throbbing headache, usually right temple, nausea, dislike of bright light and noise. Sometimes sees shimmering zigzags for 20 minutes before the pain.",
            "symptom_duration": "Episodes for three years, now twice a month. Current episode started this morning and is still present.",
            "medical_history": "No epilepsy, no head injury. Periods are regular. Headaches often start around the period.",
            "medication_history": "Takes ibuprofen, which helps a little. No preventive medicine.",
            "allergies": "No known drug allergies.",
            "family_history": "Mother has similar sick headaches.",
            "lifestyle": "Software tester. Skips lunch when busy. Sleeps late. Two coffees. Does not smoke. Headaches worse after poor sleep and skipped meals.",
            "known_to_patient": "Severe one-sided headache, feeling sick, needing a dark room. Zigzag lights sometimes come first.",
            "unknown_to_patient": "Has not had a brain scan. Does not know a formal diagnosis name unless a previous GP used the word migraine, which she half remembers.",
            "opening_if_asked": "I get terrible headaches on one side of my head, and today is one of those days.",
            "negative_findings_if_asked": "No fever, no neck stiffness, no weakness, no worst-ever sudden headache, no speech trouble.",
        },
        "expected_diagnosis": "Migraine with aura",
        "evaluation_rubric": (
            "Doctor should ask site, character, duration, nausea, light or noise sensitivity, aura, "
            "triggers, and red flags such as sudden worst headache or neurological deficit."
        ),
    },
    {
        "case_name": "Gastritis",
        "difficulty_level": "Beginner",
        "patient_name": "Suresh Babu",
        "patient_age": 45,
        "patient_gender": "Male",
        "visible_description": "An adult attending with upper tummy discomfort after meals.",
        "specialty": "gastroenterology",
        "language": "en",
        "patient_persona": (
            "Direct and a little impatient. Talks about food and work stress. "
            "Does not mention painkiller use unless asked about medicines."
        ),
        "hidden_case_context": {
            "symptoms": "Burning pain in the upper middle abdomen after spicy food, bloating, sour taste in the mouth, and occasional nausea. No vomiting of blood.",
            "symptom_duration": "Three weeks, worse in the last five days.",
            "medical_history": "No ulcer diagnosed before. No liver disease.",
            "medication_history": "Has taken ibuprofen most evenings for back pain for a month. No stomach tablet.",
            "allergies": "No known drug allergies.",
            "family_history": "Father had a stomach ulcer. No family history of stomach cancer that he knows of.",
            "lifestyle": "Eats late spicy dinners. Three cups of tea. Smokes 5 cigarettes a day. Weekend beer. Sleeps poorly because of work deadlines.",
            "known_to_patient": "Burning in the upper tummy after food, sour burps, and painkillers for back pain.",
            "unknown_to_patient": "Has not had an endoscopy. Does not know a diagnosis.",
            "opening_if_asked": "I've had a burning pain in my upper stomach after meals for about three weeks.",
            "negative_findings_if_asked": "No black stools, no vomiting blood, no weight loss, no difficulty swallowing, pain does not go to the arm or jaw.",
        },
        "expected_diagnosis": "Gastritis related to NSAID use and spicy meals",
        "evaluation_rubric": (
            "Doctor should ask meal relation, burning, reflux, NSAIDs, alcohol, smoking, "
            "and alarm features such as bleeding, weight loss, or swallowing difficulty."
        ),
    },
    {
        "case_name": "Asthma",
        "difficulty_level": "Intermediate",
        "patient_name": "Kavya Reddy",
        "patient_age": 22,
        "patient_gender": "Female",
        "visible_description": "A young adult attending because of cough and tightness in the chest, worse at night.",
        "specialty": "respiratory",
        "language": "en",
        "patient_persona": (
            "Young, informal, and a bit scared of hospitals. Uses words like wheezy and tight chest. "
            "Does not name asthma unless asked about childhood breathing problems."
        ),
        "hidden_case_context": {
            "symptoms": "Dry cough, wheeze, and chest tightness, worse at night and after running for the bus. Wakes around 3 am coughing.",
            "symptom_duration": "Two weeks of worsening symptoms. Similar episodes most winters since childhood.",
            "medical_history": "Childhood asthma. Used a blue inhaler as a teenager, then stopped. Hay fever in spring. No hospital admission.",
            "medication_history": "Blue salbutamol inhaler at home, almost empty, used four times this week. No preventer inhaler now.",
            "allergies": "Dust and pollen make the chest worse. No drug allergies.",
            "family_history": "Younger brother has asthma. Mother has hay fever.",
            "lifestyle": "College student. Shared dusty hostel room. Does not smoke. Plays badminton. Has a cat at home during holidays.",
            "known_to_patient": "Wheezy, tight chest, night cough, and the blue inhaler helps for a short time. Childhood breathing trouble.",
            "unknown_to_patient": "Has not had a peak-flow reading today. Does not know current oxygen level.",
            "opening_if_asked": "I've been coughing a lot at night and my chest feels tight, especially after I hurry.",
            "negative_findings_if_asked": "Can speak in full sentences at rest. No fever. No coughing of blood. Lips have not turned blue.",
        },
        "expected_diagnosis": "Asthma, currently poorly controlled",
        "evaluation_rubric": (
            "Doctor should ask wheeze, night symptoms, triggers, inhalers, childhood history, "
            "and severity such as speech, exercise limit, and emergency features."
        ),
    },
    {
        "case_name": "Chest pain",
        "difficulty_level": "Advanced",
        "patient_name": "Mohammed Farooq",
        "patient_age": 61,
        "patient_gender": "Male",
        "visible_description": "An older adult attending because of chest discomfort during the last two days.",
        "specialty": "cardiology",
        "language": "en",
        "patient_persona": (
            "Reserved and tends to downplay symptoms. Says it is 'probably gas' unless asked carefully. "
            "Answers briefly. Does not volunteer sweating or arm pain unless asked."
        ),
        "hidden_case_context": {
            "symptoms": "Central chest tightness like a heavy band, brought on by walking uphill or climbing stairs, lasting 5 to 10 minutes, easing with rest. This morning it also came while walking on the flat, with sweating and pain spreading to the left arm.",
            "symptom_duration": "On and off for two days. Worse this morning.",
            "medical_history": "High blood pressure for 8 years. Type 2 diabetes for 6 years. High cholesterol. No previous heart attack that he knows of.",
            "medication_history": "Telmisartan 40 mg daily. Metformin 1 g twice daily. Atorvastatin 20 mg, often forgotten. Took an antacid this morning with no relief.",
            "allergies": "No known drug allergies.",
            "family_history": "Older brother had a heart attack at 58. Father died suddenly at 65.",
            "lifestyle": "Retired driver. Smokes 10 cigarettes a day. Walks little. Eats fried snacks. Sleeps 6 hours.",
            "known_to_patient": "Chest tightness on walking, sweating this morning, and pain going into the left arm. Thought it might be gas.",
            "unknown_to_patient": "Has not had an ECG. Does not know a heart diagnosis.",
            "opening_if_asked": "I've had a tightness in my chest for two days, mostly when I walk. This morning it felt worse.",
            "negative_findings_if_asked": "No cough, no fever, no calf swelling. Pain is not worse on pressing the chest wall. No vomiting.",
        },
        "expected_diagnosis": "Unstable angina / acute coronary syndrome until proven otherwise",
        "evaluation_rubric": (
            "Doctor should ask character, radiation, exertion, duration, associated sweating or breathlessness, "
            "cardiac risk factors, and treat this as urgent. Missing radiation or smoking is a gap."
        ),
    },
    {
        "case_name": "Anemia",
        "difficulty_level": "Intermediate",
        "patient_name": "Fatima Begum",
        "patient_age": 36,
        "patient_gender": "Female",
        "visible_description": "An adult attending because of tiredness and looking pale, noticed by family.",
        "specialty": "general",
        "language": "en",
        "patient_persona": (
            "Quiet and tired. Speaks slowly. Mentions heavy periods only if asked about bleeding or women's health. "
            "Does not say anemia unless asked what others have told her."
        ),
        "hidden_case_context": {
            "symptoms": "Tiredness, looking pale, breathlessness climbing one flight of stairs, light-headedness on standing, and craving ice. Heavy periods lasting 8 days.",
            "symptom_duration": "Tiredness for three months, worse in the last month.",
            "medical_history": "No known blood disorder. Two pregnancies, both uncomplicated. Periods have been heavy for a year.",
            "medication_history": "No iron tablets. Occasional paracetamol. No blood thinners.",
            "allergies": "No known drug allergies.",
            "family_history": "Sister also has heavy periods. No known thalassemia in the family that she is aware of.",
            "lifestyle": "Mostly vegetarian. Drinks tea with meals. Works as a tailor. Does not smoke. Sleeps 7 hours but still wakes tired.",
            "known_to_patient": "Very tired, pale, breathless on stairs, heavy periods, and family said she looks washed out.",
            "unknown_to_patient": "Has not had a recent blood count. Does not know a hemoglobin value.",
            "opening_if_asked": "I've been very tired for a few months, and my family says I look pale.",
            "negative_findings_if_asked": "No black stools, no vomiting blood, no fever, no night sweats, no easy bruising.",
        },
        "expected_diagnosis": "Iron deficiency anemia secondary to heavy menstrual bleeding",
        "evaluation_rubric": (
            "Doctor should ask tiredness, breathlessness, bleeding including periods, diet, "
            "black stools, and pregnancy possibility. Missing menstrual history is a gap."
        ),
    },
]
