from ai.agents.master import MasterAgent

a = MasterAgent()
tests = [
    ("remind me to call mom at 5pm", "TASK"),
    ("I spent 500 rupees on lunch", "FINANCE"),
    ("I took my vitamins today", "HEALTH"),
    ("explain machine learning", "LEARNING"),
    ("review my resume", "CAREER"),
    ("summarize this PDF", "DOCUMENT"),
    ("open Chrome", "AUTOMATION"),
    ("how are you", "GENERAL"),
    ("show me my budget", "FINANCE"),
    ("log my weight 70kg", "HEALTH"),
    ("create a quiz on Python", "LEARNING"),
    ("set a reminder for tomorrow", "TASK"),
    ("I had a headache today", "HEALTH"),
    ("paid 200 for Uber", "FINANCE"),
    ("I earned my salary today", "FINANCE"),
]

all_pass = True
for text, expected in tests:
    result = a._classify_intent(text)
    status = "PASS" if result == expected else "FAIL"
    if status == "FAIL":
        all_pass = False
    print(f"  {status}: [{expected}] <- \"{text}\"" + (f" (got: {result})" if status == "FAIL" else ""))

print()
print("ALL INTENT TESTS PASS" if all_pass else "SOME TESTS FAILED")
