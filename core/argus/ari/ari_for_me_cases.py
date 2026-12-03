"""Was that for Ari? Follow-ups heard without "Hey Ari": (what Ari just said, what the mic heard, said to Ari?).
The first ones are lines the mic really picked up after an answer (the TV, a video, someone else); the rest are
made up and never shown to the model as examples. `python -m argus.ari.ari_eval --for-me` scores them."""

ASKED = "Oh, I see! Let me guess, tomorrow's the day you finally wake up early? What's the plan for tomorrow?"
JOKE = "Chicken? You're still using that old nickname. What's the real deal here?"
MUSIC = "Playing Famous on Spotify."
WEATHER = "It's 27 degrees in Colombo with rain this evening."
MAIL = "You have 3 new emails, the newest is from Kaancha about the invoice."
TIMER = "Timer set for 10 minutes on your phone."

CASES: list[tuple[str, str, bool]] = [
    # heard for real after an answer (Nov 2026), not said to Ari
    (ASKED, "Good Dig their ass up app Thank you very much for tuning in Appreciate it Zoom Ollama", False),
    (JOKE, "Please not scream on me Dear, I don't see any tickets and get the answer Thank you to them, have a good "
           "day", False),
    (WEATHER, "I'm still searching on YouTube videos for the best mechanical keyboards under fifty dollars", False),
    # not said to Ari
    (MUSIC, "and the defending champions take the field here at the Premadasa stadium in front of a packed crowd",
     False),
    (WEATHER, "yeah mum I'll be there by seven, just tell dad to wait a bit okay", False),
    (ASKED, "so in today's episode we're going to look at three ways to speed up your morning routine", False),
    (MAIL, "breaking news tonight, flooding across the western province has displaced thousands", False),
    (MAIL, "hello yes this is Sas speaking, who's calling please", False),
    (TIMER, "add two cups of flour and mix it gently until it just comes together", False),
    (WEATHER, "use code SAVE20 at checkout for twenty percent off your first order", False),
    (ASKED, "and that's a wicket, he's out caught behind for forty two", False),
    (TIMER, "nimali can you pass me the charger it's on the table", False),
    (MUSIC, "I said hold me closer tiny dancer count the headlights on the highway", False),
    (MAIL, "so as you can see in this diagram the mitochondria produces energy for the cell", False),
    # said to Ari
    (ASKED, "honestly nothing much, probably just gym in the morning and then work on the Argus stuff", True),
    (ASKED, "I'm going to wake up at six and go for a run before work if it doesn't rain", True),
    (JOKE, "the real deal is I need you to check if the backup ran last night", True),
    (WEATHER, "okay then remind me to take an umbrella when I leave tomorrow morning", True),
    (MUSIC, "that's not the one I meant, play the one by Kanye instead please", True),
    (WEATHER, "what about Kandy is it raining there too or just here in Colombo", True),
    (MUSIC, "turn it down a little bit it's too loud now that everyone's asleep", True),
    (MAIL, "read me the one from Kaancha then, what does she want", True),
    (MAIL, "ugh not now, I'll look at them after lunch", True),
    (TIMER, "actually make it fifteen, the rice needs longer", True),
    (TIMER, "and while that runs put some lo-fi music on", True),
    (WEATHER, "should I take the bike or the bus then", True),
    (ASKED, "probably meeting Nimali for lunch and then the dentist at four", True),
    (ASKED, "not sure yet maybe I'll finish the price watch page and then sleep early for once", True),
]
