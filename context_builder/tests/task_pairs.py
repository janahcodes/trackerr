"""Made-up (task, page) pairs: is this page part of the task? Written before any tuning.
Even-numbered tasks tune the cut-off; odd-numbered tasks are only scored."""

TASKS = [
    ("speech recognition essay", [
        "Speech recognition essay - Google Docs · docs.google.com",
        "Lecture 7: Hidden Markov Models for ASR - YouTube · youtube.com",
        "Deep Speech: Scaling up end-to-end speech recognition - arXiv · arxiv.org",
        "MFCC feature extraction explained · towardsdatascience.com"], [
        "Wireless headphones: Amazon.com: Electronics · amazon.com",
        "r/funny - hot posts · reddit.com",
        "Taylor Swift - Anti-Hero (Official Music Video) - YouTube · youtube.com",
        "Best pizza near me - Google Maps · google.com"]),
    ("shopping for a new laptop", [
        "MacBook Air M3 13-inch - Apple · apple.com",
        "Best laptops for students 2026 - The Verge · theverge.com",
        "Dell XPS 13 review - YouTube · youtube.com",
        "Lenovo ThinkPad X1 Carbon: Amazon.com: Electronics · amazon.com"], [
        "Organic chemistry homework 4 - Canvas · canvas.liu.edu",
        "Breaking news - CNN · cnn.com",
        "Instagram · instagram.com",
        "How to cook rice perfectly - Allrecipes · allrecipes.com"]),
    ("fix login bug in the react app", [
        "TypeError: cannot read properties of undefined (reading 'token') - Stack Overflow · stackoverflow.com",
        "useEffect – React · react.dev",
        "Pull request #42: fix auth redirect - GitHub · github.com",
        "JWT expiry handling in fetch interceptors - DEV Community · dev.to"], [
        "Netflix · netflix.com",
        "awesome-rust: a curated list of Rust code - GitHub · github.com",
        "NBA scores tonight - ESPN · espn.com",
        "Cheap flights to Cairo - Google Flights · google.com"]),
    ("study for organic chemistry exam", [
        "SN1 vs SN2 reactions - Khan Academy · khanacademy.org",
        "Organic Chemistry Tutor: E1 and E2 mechanisms - YouTube · youtube.com",
        "Chapter 8 practice problems - Quizlet · quizlet.com",
        "Exam 2 review slides - Canvas · canvas.liu.edu"], [
        "Twitch - Valorant stream · twitch.tv",
        "Summer dresses sale - SHEIN · shein.com",
        "Messages - Discord · discord.com",
        "Celebrity gossip roundup - BuzzFeed · buzzfeed.com"]),
    ("write cover letter for internship", [
        "Cover letter - Google Docs · docs.google.com",
        "How to write a cover letter for an internship - Indeed · indeed.com",
        "Software Engineering Intern - Careers · careers.google.com",
        "My resume - Google Docs · docs.google.com"], [
        "Minecraft speedrun world record - YouTube · youtube.com",
        "Home - Facebook · facebook.com",
        "Weather forecast New York · weather.com",
        "Bead bag tutorial - Pinterest · pinterest.com"]),
    ("plan the trip to egypt", [
        "Flights New York to Cairo - Google Flights · google.com",
        "Things to do in Luxor - Tripadvisor · tripadvisor.com",
        "Egypt visa on arrival requirements · travel.state.gov",
        "Hotels in Giza near the pyramids - Booking.com · booking.com"], [
        "Linear algebra homework - Gradescope · gradescope.com",
        "Lo-fi beats to study to - YouTube · youtube.com",
        "TikTok - For You · tiktok.com",
        "PR review: refactor database layer - GitHub · github.com"]),
    ("machine learning homework on decision trees", [
        "sklearn.tree.DecisionTreeClassifier - scikit-learn documentation · scikit-learn.org",
        "Gini impurity vs entropy - StatQuest - YouTube · youtube.com",
        "hw3_decision_trees.ipynb - Colab · colab.research.google.com",
        "Overfitting and pruning in decision trees · machinelearningmastery.com"], [
        "Order history - Amazon.com · amazon.com",
        "Elden Ring boss guide - IGN · ign.com",
        "X - Home · x.com",
        "Christmas gift ideas for mom - Etsy · etsy.com"]),
    ("read the paper on transformers", [
        "Attention Is All You Need - arXiv · arxiv.org",
        "The Illustrated Transformer - Jay Alammar · jalammar.github.io",
        "Self-attention explained - YouTube · youtube.com",
        "Positional encoding in transformers - Medium · medium.com"], [
        "Spotify - Liked songs · spotify.com",
        "How to fix a leaking faucet - YouTube · youtube.com",
        "Inbox (3) - Gmail · mail.google.com",
        "Black Friday TV deals - Best Buy · bestbuy.com"]),
    ("email the financial aid office", [
        "Inbox - Gmail · mail.google.com",
        "Financial Aid - Long Island University · liu.edu",
        "FAFSA status - Federal Student Aid · studentaid.gov",
        "Compose: question about my aid package - Gmail · mail.google.com"], [
        "Top 10 anime of 2026 - YouTube · youtube.com",
        "Wordle - The New York Times · nytimes.com",
        "Pinterest home feed · pinterest.com",
        "Reddit - r/gaming · reddit.com"]),
    ("design the fashion project mood board", [
        "Fashion mood board ideas - Pinterest · pinterest.com",
        "Moodboard - Canva · canva.com",
        "Spring 2027 runway trends - Vogue · vogue.com",
        "Color palettes for fashion design - Coolors · coolors.co"], [
        "Calculus 2 integration by parts - Khan Academy · khanacademy.org",
        "Python list comprehension - Stack Overflow · stackoverflow.com",
        "Premier League table - BBC Sport · bbc.com",
        "Netflix · netflix.com"]),
    ("practice leetcode for interviews", [
        "Two Sum - LeetCode · leetcode.com",
        "Dynamic programming patterns - NeetCode - YouTube · youtube.com",
        "Binary search template explained - LeetCode Discuss · leetcode.com",
        "Grokking the coding interview - Educative · educative.io"], [
        "Shein haul try on - YouTube · youtube.com",
        "Facebook Marketplace · facebook.com",
        "Recipes for dinner tonight · allrecipes.com",
        "Celebrity news - People · people.com"]),
    ("prepare honors conference proposal", [
        "Honors conference proposal - Google Docs · docs.google.com",
        "Call for proposals - National Collegiate Honors Council · nchchonors.org",
        "How to write a strong abstract · writingcenter.unc.edu",
        "Proposal outline - Notion · notion.so"], [
        "Fortnite item shop today · fortnite.gg",
        "Instagram reels · instagram.com",
        "Amazon.com: closet organizer · amazon.com",
        "Sports highlights - YouTube · youtube.com"]),
]
