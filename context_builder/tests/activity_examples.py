"""Made-up page titles and apps with the activity a person would give them.

Used to measure the activity model (see eval_activity.py), never to train it.
Written before tuning, so the score is honest. "?" means there is no way to tell from
the name alone: the right answer is to show the name and not guess.
"""

EXAMPLES = [
    # Writing
    ("Speech recognition essay - Google Docs · docs.google.com", "Writing"),
    ("Final report draft.docx (Microsoft Word)", "Writing"),
    ("Microsoft Word (Mac app)", "Writing"),
    ("Pages (Mac app)", "Writing"),
    ("Cover letter - Google Docs · docs.google.com", "Writing"),
    ("Untitled document - Google Docs · docs.google.com", "Writing"),
    ("Honors conference proposal - Google Docs · docs.google.com", "Writing"),
    ("Overleaf, Online LaTeX Editor - thesis.tex · overleaf.com", "Writing"),
    ("Notion – Lab report outline · notion.so", "Writing"),
    ("Grammarly · app.grammarly.com", "Writing"),
    # Reading
    ("Attention Is All You Need - arXiv · arxiv.org", "Reading"),
    ("How transformers work, explained - Medium · medium.com", "Reading"),
    ("chapter3.pdf · drive.google.com", "Reading"),
    ("Preview (Mac app)", "Reading"),
    ("Books (Mac app)", "Reading"),
    ("The Atlantic: The future of work · theatlantic.com", "Reading"),
    ("pandas.DataFrame.merge — pandas documentation · pandas.pydata.org", "Reading"),
    ("Kindle Cloud Reader · read.amazon.com", "Reading"),
    # Researching
    ("hidden markov model speech recognition - Google Search · google.com", "Researching"),
    ("best laptop for machine learning reddit - Google Search · google.com", "Researching"),
    ("Google Scholar: deep speech recognition · scholar.google.com", "Researching"),
    ("Wikipedia: Mel-frequency cepstrum · en.wikipedia.org", "Researching"),
    ("Perplexity · perplexity.ai", "Researching"),
    ("JSTOR: Search results · jstor.org", "Researching"),
    ("python asyncio gather exceptions - Stack Overflow · stackoverflow.com", "Researching"),
    # Coding
    ("janahcodes/trackerr: Chrome focus tracker: scores your focus · github.com", "Coding"),
    ("Pull request #6 · janahcodes/trackerr · github.com", "Coding"),
    ("Visual Studio Code (Mac app)", "Coding"),
    ("Terminal (Mac app)", "Coding"),
    ("Xcode (Mac app)", "Coding"),
    ("project2.ipynb - Colaboratory · colab.research.google.com", "Coding"),
    ("localhost:8888/lab · localhost:8888", "Coding"),
    ("Actions · janahcodes/scamshield · github.com", "Coding"),
    ("PyCharm (Mac app)", "Coding"),
    ("Docker Desktop (Mac app)", "Coding"),
    ("LeetCode - Two Sum · leetcode.com", "Coding"),
    # Studying
    ("AI 686 Speech Recognition - Lecture 7 slides · drive.google.com", "Studying"),
    ("Course: Natural Language Processing - Blackboard · blackboard.liu.edu", "Studying"),
    ("Quizlet: Speech phonetics flashcards · quizlet.com", "Studying"),
    ("Khan Academy: Linear algebra · khanacademy.org", "Studying"),
    ("Coursera | Machine Learning Specialization · coursera.org", "Studying"),
    ("Homework 3 - Canvas · canvas.instructure.com", "Studying"),
    ("Lecture 4: HMMs - YouTube · youtube.com", "Studying"),
    # Email and messages
    ("Inbox (3) - gmail · mail.google.com", "Email and messages"),
    ("Mail (Mac app)", "Email and messages"),
    ("Messages (Mac app)", "Email and messages"),
    ("WhatsApp (Mac app)", "Email and messages"),
    ("Slack | general | Class group · app.slack.com", "Email and messages"),
    ("Outlook – Financial aid office reply · outlook.office.com", "Email and messages"),
    ("Discord | #homework-help · discord.com", "Email and messages"),
    ("Microsoft Teams (Mac app)", "Email and messages"),
    # Planning
    ("Google Calendar - Week of December 21 · calendar.google.com", "Planning"),
    ("Calendar (Mac app)", "Planning"),
    ("Reminders (Mac app)", "Planning"),
    ("Todoist: Today · app.todoist.com", "Planning"),
    ("Trello board: Fashion project · trello.com", "Planning"),
    ("Spring 2027 schedule planner - MyLIU · my.liu.edu", "Planning"),
    # Shopping
    ("Amazon.com: Wireless headphones: Electronics · amazon.com", "Shopping"),
    ("Amazon.com Shopping Cart · amazon.com", "Shopping"),
    ("SHEIN Women's Dresses · us.shein.com", "Shopping"),
    ("IKEA PAX wardrobe · ikea.com", "Shopping"),
    ("Etsy: handmade bead bag · etsy.com", "Shopping"),
    ("Checkout - Target · target.com", "Shopping"),
    ("Your Orders · amazon.com", "Shopping"),
    ("Zara: New in · zara.com", "Shopping"),
    # Social media
    ("Instagram · instagram.com", "Social media"),
    ("(20) Home / X · x.com", "Social media"),
    ("TikTok - Make Your Day · tiktok.com", "Social media"),
    ("r/MachineLearning · reddit.com", "Social media"),
    ("Pinterest: bead bag ideas · pinterest.com", "Social media"),
    ("Facebook · facebook.com", "Social media"),
    ("LinkedIn Feed · linkedin.com", "Social media"),
    # Watching videos
    ("Funniest cat videos 2026 - YouTube · youtube.com", "Watching videos"),
    ("Netflix · netflix.com", "Watching videos"),
    ("Twitch · twitch.tv", "Watching videos"),
    ("TV (Mac app)", "Watching videos"),
    ("Hulu | Watch · hulu.com", "Watching videos"),
    # Listening to music
    ("Spotify - Web Player: Listen to Music, Podcasts, and Audiobooks · open.spotify.com", "Listening to music"),
    ("Music (Mac app)", "Listening to music"),
    ("Spotify (Mac app)", "Listening to music"),
    ("SoundCloud · soundcloud.com", "Listening to music"),
    ("lofi hip hop radio - beats to study to - YouTube · youtube.com", "Listening to music"),
    # Cannot tell from the name alone: show the name, do not guess
    ("Raycast (Mac app)", "?"),
    ("ChatGPT · chatgpt.com", "?"),
    ("Notes (Mac app)", "?"),
    ("Finder (Mac app)", "?"),
    ("Safari (Mac app)", "?"),
    ("Google Drive · drive.google.com", "?"),
]
