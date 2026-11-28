"""MYNAH's voice in the maths game (Bhookha Saanp): what she says, in which tone, never twice in a row.

The same idea as backend/coach.py (and the same Coach shuffle bag and TONES), with one addition:
maths lines are templates with slots, because every question has its own numbers and fruits:

    {n} {from} {k} {t}   a number (spoken as a pre-recorded number clip when there is no key)
    {fruit}              a fruit name in the child's language
    {op}                 an operation, itself a template: "प्लस {n}", "{n} गुना", "plus {n}, {t} times"

With a speech key MYNAH speaks each line as one sentence (cached by its text). With no key, a line
is joined from pre-recorded pieces: the words before a number, the number clip, the words after
(render() returns those pieces; backend/pregen.py records them all).

The engine (backend/math_engine.py) decides when to speak and which moment it is; this module
only decides how. MYNAH is female: Hindi uses feminine first-person verbs ("मैं सुन रही हूँ").
The child is never gendered: "चलें" (let's go), imperatives, "हम" (we).
The Hindi and Gujarati lines are our own and need a native speaker's review.
"""
import re

from .coach import TONES, Coach

# moment -> tone (coach.TONES: pace, pitch, expressiveness for Sarvam Bulbul)
SITUATIONS = {
    "start": "cheer", "path_first": "warm", "path_next": "warm", "ask_tail": "warm", "at_dot": "warm",
    "ask_one_path": "warm", "retry_slow": "gentle", "right": "cheer", "close_miss": "gentle", "not_yet": "gentle",
    "think": "calm", "strategy_praise": "cheer", "counting_on_praise": "cheer", "goal": "cheer", "goal_alone": "cheer",
    "one_more": "cheer", "easier": "warm", "harder": "cheer", "level_up": "cheer", "did_you_say": "calm",
    "tap_offer": "warm", "did_not_hear": "calm", "confirm_no": "calm", "are_you_there": "calm", "sit_waiting": "calm",
    "take_break": "calm", "welcome_back": "cheer", "sure": "warm", "comfort": "gentle", "show_intro": "gentle",
    "show_tail": "gentle", "tell": "warm", "skip_tell": "warm", "goodbye": "cheer", "time_up": "warm",
    "back_to_question": "warm", "count_hop": "warm", "fact": "warm",
    "hint_add_10": "gentle", "hint_sub_10": "gentle", "hint_add_9": "gentle", "hint_add_11": "gentle",
    "hint_add_small": "gentle", "hint_sub_small": "gentle", "hint_cross_ten": "gentle", "hint_double": "gentle",
    "hint_mul": "gentle", "hint_half": "gentle", "hint_skip": "gentle",
    "level_1": "cheer", "level_2": "cheer", "level_3": "cheer", "level_4": "cheer", "level_5": "cheer",
}

# how each operation is said: {n} the step, {t} how many times
OPS = {
    "hi-IN": {"+": "प्लस {n}", "-": "माइनस {n}", "x": "{n} गुना", "/": "आधा", "double": "दुगना", "skip": "प्लस {n}, {t} बार"},
    "en-IN": {"+": "plus {n}", "-": "minus {n}", "x": "times {n}", "/": "half", "double": "double", "skip": "plus {n}, {t} times"},
    "gu-IN": {"+": "પ્લસ {n}", "-": "માઇનસ {n}", "x": "{n} ગણા", "/": "અડધું", "double": "બમણું", "skip": "પ્લસ {n}, {t} વાર"},
}

LINES = {
    "hi-IN": {  # native-speaker review
        "start": ["नमस्ते! मैं मैना हूँ। चलो, भूखे साँप को फल खिलाएँ!", "भूखा साँप तैयार है! चलो, सुनहरे अंडे तक चलें!",
                  "आज साँप बहुत भूखा है! नंबर बोलकर उसे रास्ता दिखाओ!"],
        "path_first": ["{fruit} वाले रास्ते पर {op} है,", "{fruit} वाले रास्ते पर {op},", "{fruit} की तरफ़ {op},"],
        "path_next": ["{fruit} वाले पर {op}।", "और {fruit} वाले पर {op}।", "{fruit} की तरफ़ {op}।"],
        "ask_tail": ["कहाँ चलें? नंबर बोलो!", "किस नंबर पर जाएँ? बोलो!", "साँप कहाँ जाए? नंबर बताओ!", "बोलो, कौन सा नंबर?"],
        "at_dot": ["हम {from} पर हैं।", "साँप {from} पर है।"],
        "ask_one_path": ["{fruit} वाले रास्ते पर कहाँ पहुँचेंगे?", "{fruit} वाला रास्ता, {from} {op}। कहाँ पहुँचेंगे?",
                         "{from} {op} करें, तो कहाँ पहुँचेंगे?"],
        "retry_slow": ["धीरे से सोचो। {fruit} वाले रास्ते पर {op}। {from} से कहाँ पहुँचेंगे?",
                       "चलो फिर से। {from} {op}, कितना हुआ?", "आराम से। {fruit} वाला रास्ता, {from} {op}। बोलो?"],
        "right": ["शाबाश! यहाँ तक पहुँच गए, {n}!", "हाँ! {n}! साँप ने फल खा लिया!", "बिल्कुल सही, {n}! यम्म!",
                  "वाह! {n} पर पहुँच गए!", "एकदम सही! {n}!"],
        "close_miss": ["अरे, बहुत पास!", "लगभग! बस थोड़ा सा!", "करीब-करीब!"],
        "not_yet": ["हम्म, चलो साथ में सोचते हैं।", "कोई बात नहीं, फिर से देखते हैं।", "उफ़, साँप को नींद आ गई! चलो फिर सोचें।"],
        "think": ["आराम से सोचो, मैं यहीं हूँ।", "कोई जल्दी नहीं, सोच लो।", "मैं सुन रही हूँ, जब तैयार हो बोलना।",
                  "सोचो सोचो… मैं इंतज़ार कर रही हूँ।"],
        "strategy_praise": ["देखा? तरीका काम कर गया!", "वाह, तुमने तरीका लगाया! शाबाश!", "बिल्कुल ऐसे ही सोचते हैं!"],
        "counting_on_praise": ["वाह, गिनते-गिनते पहुँच गए! बढ़िया तरीका!", "गिनकर आगे बढ़े, बहुत अच्छे!", "आगे गिनना, एकदम सही तरीका!"],
        "goal_alone": ["{k} फल, सब अपने आप!", "सुनहरा अंडा! {k} फल, बिना मदद के!", "अंडा फूट गया! {k} फल, सब ख़ुद से!"],
        "goal": ["सुनहरा अंडा मिल गया! {k} फल खाए!", "हुर्रे! अंडे से छोटा साँप निकला! {k} फल!", "हम पहुँच गए! {k} फल, शाबाश!"],
        "one_more": ["एक और? चलो, नया बोर्ड!", "चलो, एक और बोर्ड!", "अगला बोर्ड तैयार है!"],
        "easier": ["चलो, एक आसान वाला!", "अब एक आसान सा!", "ये लो, एक छोटा वाला!"],
        "harder": ["ठीक है, अब थोड़ा मुश्किल वाला!", "चलो, बड़ी छलांग वाला!", "अब एक चुनौती!"],
        "level_up": ["तुम तो कमाल हो! बड़े बोर्ड पे चलें?", "बड़े बोर्ड पे चलें? हाँ या ना?", "अब अगला लेवल? बड़े बोर्ड पे चलें?"],
        "did_you_say": ["एक बार और बोलो?", "मैं ठीक से सुन नहीं पाई, एक बार और?", "फिर से बोलना ज़रा?"],
        "tap_offer": ["या फल पर टैप करो!", "बोलना मुश्किल लगे, तो फल पर टैप करो!", "फल को छूकर भी चुन सकते हो!"],
        "did_not_hear": ["मैं सुन नहीं पाई। नंबर बोलो?", "हम्म? फिर से बोलो?", "थोड़ा ज़ोर से बोलो?"],
        "confirm_no": ["ओह! तो फिर से बोलो।", "अच्छा, फिर से बताओ!", "ठीक है, कौन सा नंबर?"],
        "are_you_there": ["तुम वहाँ हो? मैं इंतज़ार कर रही हूँ!", "हैलो? साँप तुम्हें ढूँढ रहा है!", "कहाँ हो? मैं यहीं हूँ!"],
        "sit_waiting": ["मैं यहीं बैठी हूँ। जब तैयार हो, बस 'चलो' बोलना!", "ठीक है, मैं रुकती हूँ। 'चलो' बोलो, तो फिर खेलेंगे!"],
        "take_break": ["ठीक है, थोड़ा आराम कर लेते हैं। 'चलो' बोलना!", "अच्छा, छोटा सा ब्रेक! मैं यहीं हूँ।"],
        "welcome_back": ["वापस आ गए! चलो खेलें!", "चलो, फिर से!", "बढ़िया, फिर शुरू करते हैं!"],
        "sure": ["हाँ, फिर से सुनो!", "ज़रूर! सुनो।", "अच्छा, एक बार और।"],
        "comfort": ["कोई बात नहीं! हम साथ में करेंगे।", "घबराओ मत, मैं मदद करती हूँ।", "मुश्किल लगे तो भी ठीक है, धीरे-धीरे।"],
        "show_intro": ["देखो, मैं गिनती हूँ। {from}…", "चलो साथ में गिनें। {from}…", "साँप के साथ गिनो। {from}…"],
        "count_hop": ["{n}…"],
        "show_tail": ["…और फिर?", "अब तुम बोलो, कहाँ?", "…आगे?"],
        "tell": ["{from} {op} होता है {n}। चलो, वहाँ चलें!", "ये {n} है! {from} {op}, बराबर {n}। साँप चला!",
                 "देखो, {n}! इसका अभ्यास बाद में करेंगे।"],
        "skip_tell": ["ठीक है! ये {n} था। आगे चलें!", "चलो आगे! जवाब था {n}।"],
        "goodbye": ["आज बहुत मज़ा आया! फिर मिलेंगे, बाय-बाय!", "शाबाश! आज के लिए बस। फिर खेलेंगे!", "बहुत बढ़िया खेला! टाटा!"],
        "time_up": ["अब मुझे जाना है। आज बहुत अच्छा खेला! बाय!"],
        "back_to_question": ["अच्छा! चलो, अब साँप भूखा है।", "मज़ेदार! अब वापस खेल पर।"],
        "fact": ["{from} {op}, बराबर {n}।"],
        "hint_add_10": ["10 आगे मतलब ठीक एक लाइन नीचे!", "प्लस दस? सीधे एक लाइन नीचे देखो!"],
        "hint_sub_10": ["10 पीछे मतलब ठीक एक लाइन ऊपर!", "माइनस दस? एक लाइन ऊपर देखो!"],
        "hint_add_9": ["पहले 10 आगे, फिर 1 पीछे।", "एक लाइन नीचे, फिर एक कदम पीछे!"],
        "hint_add_11": ["पहले 10 आगे, फिर 1 और आगे।", "एक लाइन नीचे, फिर एक कदम आगे!"],
        "hint_add_small": ["{from} से आगे गिनो…", "{from} मन में रखो, और आगे गिनो!"],
        "hint_sub_small": ["{from} से पीछे गिनो…", "{from} से उल्टा गिनो!"],
        "hint_cross_ten": ["पहले अगले दस तक चलो, फिर बाकी।", "{from} से अगले दस तक कितने? फिर बचे हुए जोड़ो!"],
        "hint_double": ["दुगना मतलब {from} और {from}!", "{from} में {from} जोड़ो!"],
        "hint_mul": ["{k} बार {from} की छलांग…", "{from}, {k} बार! छलांग लगाओ!"],
        "hint_half": ["आधा मतलब दो बराबर हिस्से!", "{from} के दो बराबर हिस्से करो!"],
        "hint_skip": ["{n} की छलांग, {t} बार!", "{from} से {n}-{n} करके, {t} बार आगे!"],
        "level_1": ["गिनती के पत्थर! एक से दस तक।"], "level_2": ["छोटा बगीचा! बीस तक के नंबर।"],
        "level_3": ["सौ का मैदान! बड़ा बोर्ड।"], "level_4": ["छलांग वाला जंगल! नौ, ग्यारह और दुगना।"],
        "level_5": ["जादुई छलांगें! गुणा और भाग।"],
    },
    "en-IN": {
        "start": ["Hi! I'm Mynah. Let's feed the hungry snake!", "The hungry snake is ready! Let's find the golden egg!",
                  "The snake is so hungry today! Say a number to show it the way!"],
        "path_first": ["The {fruit} path says {op},", "On the {fruit} path, {op},", "The {fruit} path, {op},"],
        "path_next": ["the {fruit} path, {op}.", "and the {fruit} path, {op}.", "{fruit} path, {op}."],
        "ask_tail": ["Where shall we go? Say the number!", "Which number? Tell me!",
                     "Where should the snake go? Say the number!", "Say it, which number?"],
        "at_dot": ["We're on {from}.", "The snake is on {from}."],
        "ask_one_path": ["Where does the {fruit} path land?", "The {fruit} path, {from} {op}. Where do we land?",
                         "{from} {op}. Where do we land?"],
        "retry_slow": ["Think slowly. The {fruit} path is {op}. From {from}, where do we land?",
                       "Let's try again. {from} {op}, what is it?", "No rush. The {fruit} path, {from} {op}. Tell me?"],
        "right": ["Well done! We made it to {n}!", "Yes! {n}! The snake ate the fruit!", "Exactly right, {n}! Yum!",
                  "Wow! We reached {n}!", "Perfect! {n}!"],
        "close_miss": ["Ooh, so close!", "Almost! Just a little bit!", "Nearly there!"],
        "not_yet": ["Hmm, let's think together.", "That's okay, let's look again.", "Oops, the snake got sleepy! Let's think again."],
        "think": ["Take your time, I'm right here.", "No hurry, have a think.", "I'm listening. Tell me when you're ready.",
                  "Think, think... I'm waiting."],
        "strategy_praise": ["See? The trick worked!", "You used the trick! Well done!", "That's exactly how to think about it!"],
        "counting_on_praise": ["You counted on to get there! Great thinking!", "Counting on, step by step. Lovely!",
                               "Counting on is a super trick!"],
        "goal_alone": ["{k} fruits, all by yourself!", "The golden egg! {k} fruits, no help at all!",
                       "The egg hatched! {k} fruits, all on your own!"],
        "goal": ["We found the golden egg! {k} fruits!", "Hooray! A baby snake hatched! {k} fruits!", "We made it! {k} fruits, well done!"],
        "one_more": ["One more? Let's go, new board!", "Let's do another board!", "The next board is ready!"],
        "easier": ["Let's do an easy one!", "Here's an easier one!", "Let's try a small one!"],
        "harder": ["Okay, a tougher one now!", "Let's take bigger jumps!", "Here's a challenge!"],
        "level_up": ["You're amazing! Shall we go to the big board?", "Shall we try the big board? Yes or no?",
                     "Ready for the next level? The big board?"],
        "did_you_say": ["Say it once more?", "I didn't quite catch that. Once more?", "Can you say that again?"],
        "tap_offer": ["Or tap a fruit!", "You can also tap a fruit!", "If it's hard to say, tap a fruit!"],
        "did_not_hear": ["I couldn't hear that. Say the number?", "Hmm? Say it again?", "A little louder?"],
        "confirm_no": ["Oh! Then say it again.", "Okay, tell me again!", "Alright, which number?"],
        "are_you_there": ["Are you there? I'm waiting for you!", "Hello? The snake is looking for you!", "Where are you? I'm right here!"],
        "sit_waiting": ["I'm sitting right here. When you're ready, just say 'chalo'!",
                        "Okay, I'll wait. Say 'let's go' and we'll play again!"],
        "take_break": ["Okay, let's take a little break. Say 'let's go' when you're ready!", "Sure, a small break! I'm right here."],
        "welcome_back": ["You're back! Let's play!", "Let's go again!", "Great, let's carry on!"],
        "sure": ["Sure, listen again!", "Of course! Listen.", "Okay, once more."],
        "comfort": ["That's okay! We'll do it together.", "Don't worry, I'll help you.", "It's fine if it feels hard. Slowly does it."],
        "show_intro": ["Watch, I'll count. {from}...", "Let's count together. {from}...", "Count with the snake. {from}..."],
        "count_hop": ["{n}..."],
        "show_tail": ["...and then?", "Now you say it. Where?", "...next?"],
        "tell": ["{from} {op} makes {n}. Let's go there!", "It's {n}! {from} {op} is {n}. Off we go!",
                 "Look, {n}! We'll practise this one later."],
        "skip_tell": ["Okay! It was {n}. Let's go on!", "On we go! The answer was {n}."],
        "goodbye": ["That was so much fun! See you soon, bye-bye!", "Well done! That's all for today. Let's play again!",
                    "You played so well! Bye!"],
        "time_up": ["I have to go now. You played so well today! Bye!"],
        "back_to_question": ["Nice! Now, the snake is hungry.", "Fun! Back to our game."],
        "fact": ["{from} {op} equals {n}."],
        "hint_add_10": ["10 ahead means exactly one row down!", "Plus ten? Look straight one row down!"],
        "hint_sub_10": ["10 back means exactly one row up!", "Minus ten? Look one row up!"],
        "hint_add_9": ["First 10 ahead, then 1 back.", "One row down, then one step back!"],
        "hint_add_11": ["First 10 ahead, then 1 more.", "One row down, then one step forward!"],
        "hint_add_small": ["Count on from {from}...", "Keep {from} in your head and count on!"],
        "hint_sub_small": ["Count back from {from}...", "Count backwards from {from}!"],
        "hint_cross_ten": ["First go up to the next ten, then the rest.", "How many from {from} to the next ten? Then add the rest!"],
        "hint_double": ["Double means {from} and {from}!", "Add {from} to {from}!"],
        "hint_mul": ["{k} jumps of {from}...", "{from}, {k} times! Jump, jump!"],
        "hint_half": ["Half means two equal parts!", "Split {from} into two equal parts!"],
        "hint_skip": ["Jumps of {n}, {t} times!", "From {from}, jump {n} at a time, {t} times!"],
        "level_1": ["Counting Stones! One to ten."], "level_2": ["Little Garden! Numbers up to twenty."],
        "level_3": ["Hundred Field! The big board."], "level_4": ["Jumpy Jungle! Nine, eleven and doubles."],
        "level_5": ["Magic Jumps! Times and halves."],
    },
    "gu-IN": {  # native-speaker review
        "start": ["નમસ્તે! હું મેના છું. ચાલો, ભૂખ્યા સાપને ફળ ખવડાવીએ!", "ભૂખ્યો સાપ તૈયાર છે! ચાલો, સોનેરી ઈંડા સુધી જઈએ!",
                  "આજે સાપને બહુ ભૂખ લાગી છે! નંબર બોલીને રસ્તો બતાવ!"],
        "path_first": ["{fruit} વાળા રસ્તે {op} છે,", "{fruit} વાળા રસ્તે {op},", "{fruit} તરફ {op},"],
        "path_next": ["{fruit} વાળા રસ્તે {op}.", "અને {fruit} વાળા રસ્તે {op}.", "{fruit} તરફ {op}."],
        "ask_tail": ["ક્યાં જઈએ? નંબર બોલ!", "કયા નંબર પર જઈએ? બોલ!", "સાપ ક્યાં જાય? નંબર કહે!", "બોલ, કયો નંબર?"],
        "at_dot": ["આપણે {from} પર છીએ.", "સાપ {from} પર છે."],
        "ask_one_path": ["{fruit} વાળા રસ્તે ક્યાં પહોંચીશું?", "{fruit} વાળો રસ્તો, {from} {op}. ક્યાં પહોંચીશું?",
                         "{from} {op} કરીએ, તો ક્યાં પહોંચીએ?"],
        "retry_slow": ["ધીમે ધીમે વિચાર. {fruit} વાળા રસ્તે {op}. {from} થી ક્યાં પહોંચીશું?",
                       "ચાલો ફરીથી. {from} {op}, કેટલા થયા?", "આરામથી. {fruit} વાળો રસ્તો, {from} {op}. બોલ?"],
        "right": ["શાબાશ! અહીં સુધી પહોંચી ગયા, {n}!", "હા! {n}! સાપે ફળ ખાઈ લીધું!", "એકદમ સાચું, {n}! યમ્મ!",
                  "વાહ! {n} પર પહોંચી ગયા!", "બરાબર! {n}!"],
        "close_miss": ["અરે, બહુ નજીક!", "લગભગ! બસ થોડું!", "નજીક નજીક!"],
        "not_yet": ["હમ્મ, ચાલો સાથે વિચારીએ.", "કંઈ વાંધો નહીં, ફરી જોઈએ.", "અરે, સાપને ઊંઘ આવી ગઈ! ચાલો ફરી વિચારીએ."],
        "think": ["આરામથી વિચાર, હું અહીં જ છું.", "કોઈ ઉતાવળ નથી, વિચારી લે.", "હું સાંભળું છું, તૈયાર હોય ત્યારે બોલજે.",
                  "વિચાર વિચાર… હું રાહ જોઉં છું."],
        "strategy_praise": ["જોયું? રીત કામ કરી ગઈ!", "વાહ, તેં રીત વાપરી! શાબાશ!", "બસ આમ જ વિચારાય!"],
        "counting_on_praise": ["વાહ, ગણતાં ગણતાં પહોંચી ગયા! સરસ રીત!", "આગળ ગણીને પહોંચ્યા, બહુ સરસ!", "આગળ ગણવું, એકદમ સાચી રીત!"],
        "goal_alone": ["{k} ફળ, બધાં જાતે!", "સોનેરી ઈંડું! {k} ફળ, કોઈ મદદ વગર!", "ઈંડું ફૂટ્યું! {k} ફળ, બધાં જાતે!"],
        "goal": ["સોનેરી ઈંડું મળી ગયું! {k} ફળ ખાધાં!", "હુર્રે! ઈંડામાંથી નાનો સાપ નીકળ્યો! {k} ફળ!", "આપણે પહોંચી ગયા! {k} ફળ, શાબાશ!"],
        "one_more": ["એક વધુ? ચાલો, નવું બોર્ડ!", "ચાલો, એક વધુ બોર્ડ!", "આગળનું બોર્ડ તૈયાર છે!"],
        "easier": ["ચાલો, એક સહેલું!", "હવે એક સહેલું!", "લે, એક નાનું!"],
        "harder": ["સારું, હવે થોડું અઘરું!", "ચાલો, મોટા કૂદકા!", "હવે એક પડકાર!"],
        "level_up": ["તું તો કમાલ છે! મોટા બોર્ડ પર જઈએ?", "મોટા બોર્ડ પર જઈએ? હા કે ના?", "હવે આગળનું લેવલ? મોટું બોર્ડ?"],
        "did_you_say": ["એક વાર ફરી બોલ?", "મને બરાબર સંભળાયું નહીં, એક વાર ફરી?", "ફરીથી બોલીશ?"],
        "tap_offer": ["અથવા ફળ પર ટેપ કર!", "બોલવું અઘરું લાગે, તો ફળ પર ટેપ કર!", "ફળને અડીને પણ પસંદ કરી શકાય!"],
        "did_not_hear": ["મને સંભળાયું નહીં. નંબર બોલ?", "હમ્મ? ફરી બોલ?", "થોડું મોટેથી બોલ?"],
        "confirm_no": ["ઓહ! તો ફરી બોલ.", "સારું, ફરી કહે!", "ભલે, કયો નંબર?"],
        "are_you_there": ["તું ત્યાં છે? હું રાહ જોઉં છું!", "હેલો? સાપ તને શોધે છે!", "ક્યાં છે? હું અહીં જ છું!"],
        "sit_waiting": ["હું અહીં જ બેઠી છું. તૈયાર હોય ત્યારે બસ 'ચાલો' બોલજે!", "સારું, હું રાહ જોઉં છું. 'ચાલો' બોલ, એટલે ફરી રમીશું!"],
        "take_break": ["સારું, થોડો આરામ કરી લઈએ. 'ચાલો' બોલજે!", "ભલે, નાનો બ્રેક! હું અહીં જ છું."],
        "welcome_back": ["પાછા આવી ગયા! ચાલો રમીએ!", "ચાલો, ફરીથી!", "સરસ, ફરી શરૂ કરીએ!"],
        "sure": ["હા, ફરી સાંભળ!", "જરૂર! સાંભળ.", "સારું, એક વાર ફરી."],
        "comfort": ["કંઈ વાંધો નહીં! આપણે સાથે કરીશું.", "ગભરાઈશ નહીં, હું મદદ કરું છું.", "અઘરું લાગે તો પણ ચાલે, ધીમે ધીમે."],
        "show_intro": ["જો, હું ગણું છું. {from}…", "ચાલો સાથે ગણીએ. {from}…", "સાપ સાથે ગણ. {from}…"],
        "count_hop": ["{n}…"],
        "show_tail": ["…અને પછી?", "હવે તું બોલ, ક્યાં?", "…આગળ?"],
        "tell": ["{from} {op} એટલે {n}. ચાલો, ત્યાં જઈએ!", "આ {n} છે! {from} {op}, બરાબર {n}. સાપ ચાલ્યો!",
                 "જો, {n}! આનો અભ્યાસ પછી કરીશું."],
        "skip_tell": ["સારું! આ {n} હતું. આગળ ચાલો!", "ચાલો આગળ! જવાબ હતો {n}."],
        "goodbye": ["આજે બહુ મજા આવી! ફરી મળીશું, આવજો!", "શાબાશ! આજ માટે બસ. ફરી રમીશું!", "બહુ સરસ રમ્યા! આવજો!"],
        "time_up": ["હવે મારે જવું છે. આજે બહુ સરસ રમ્યા! આવજો!"],
        "back_to_question": ["સરસ! ચાલો, હવે સાપને ભૂખ લાગી છે.", "મજાનું! હવે પાછા રમતમાં."],
        "fact": ["{from} {op}, બરાબર {n}."],
        "hint_add_10": ["10 આગળ એટલે બરાબર એક લાઇન નીચે!", "પ્લસ દસ? સીધું એક લાઇન નીચે જો!"],
        "hint_sub_10": ["10 પાછળ એટલે બરાબર એક લાઇન ઉપર!", "માઇનસ દસ? એક લાઇન ઉપર જો!"],
        "hint_add_9": ["પહેલાં 10 આગળ, પછી 1 પાછળ.", "એક લાઇન નીચે, પછી એક ડગલું પાછળ!"],
        "hint_add_11": ["પહેલાં 10 આગળ, પછી 1 વધુ આગળ.", "એક લાઇન નીચે, પછી એક ડગલું આગળ!"],
        "hint_add_small": ["{from} થી આગળ ગણ…", "{from} મનમાં રાખ, અને આગળ ગણ!"],
        "hint_sub_small": ["{from} થી પાછળ ગણ…", "{from} થી ઊંધું ગણ!"],
        "hint_cross_ten": ["પહેલાં આગળના દસ સુધી જા, પછી બાકીના.", "{from} થી આગળના દસ સુધી કેટલા? પછી બાકીના ઉમેર!"],
        "hint_double": ["બમણું એટલે {from} અને {from}!", "{from} માં {from} ઉમેર!"],
        "hint_mul": ["{k} વાર {from} નો કૂદકો…", "{from}, {k} વાર! કૂદકા માર!"],
        "hint_half": ["અડધું એટલે બે સરખા ભાગ!", "{from} ના બે સરખા ભાગ કર!"],
        "hint_skip": ["{n} નો કૂદકો, {t} વાર!", "{from} થી {n}-{n} કરીને, {t} વાર આગળ!"],
        "level_1": ["ગણતરીના પથ્થર! એકથી દસ."], "level_2": ["નાનો બગીચો! વીસ સુધીના નંબર."],
        "level_3": ["સો ખાનાનું મેદાન! મોટું બોર્ડ."], "level_4": ["કૂદકાનું જંગલ! નવ, અગિયાર અને બમણું."],
        "level_5": ["જાદુઈ કૂદકા! ગુણાકાર અને ભાગાકાર."],
    },
}

HINT_FOR_TAG = {"add_10": "hint_add_10", "sub_10": "hint_sub_10", "add_9": "hint_add_9", "add_11": "hint_add_11",
                "add_small": "hint_add_small", "sub_small": "hint_sub_small", "cross_ten": "hint_cross_ten",
                "double": "hint_double", "mul_2": "hint_mul", "mul_3": "hint_mul", "mul_5": "hint_mul",
                "half": "hint_half", "skip_n": "hint_skip"}

_SLOT = re.compile(r"\{(\w+)\}")
NUMBER_SLOTS = {"n", "from", "k", "t"}


SPEED = 0.95  # a little slower than conversation, for young listeners


def tone_of(situation: str) -> tuple[float, float, float]:
    return TONES[SITUATIONS[situation]]


def clip_tone(kind: str, situation: str | None) -> tuple[float, float, float | None]:
    """(pace, pitch, expressiveness) of one clip: a line's own words in the moment's tone; numbers,
    fruit names and operation words in a neutral voice (so one recording fits every line)."""
    if kind == "t" and situation:
        pace, pitch, temp = tone_of(situation)
        return round(pace * SPEED, 3), pitch, temp
    return SPEED, 0.0, None


def op_template(lang: str, op: dict) -> tuple[str, dict]:
    """The words for an operation, as a template and its number slots."""
    words = OPS.get(lang, OPS["en-IN"])
    if op["tag"] == "double":
        return words["double"], {}
    if op["tag"] == "half":
        return words["/"], {}
    if op["tag"] == "skip_n":
        return words["skip"], {"n": op["n"], "t": op["times"]}
    return words[op["sym"]], {"n": op["n"]}


def render(lang: str, template: str, slots: dict, fruit_name=None) -> list[tuple[str, object]]:
    """A template as pieces: ("t", words), ("num", 33). {op} expands to its own pieces."""
    out: list[tuple[str, object]] = []
    pos = 0
    for m in _SLOT.finditer(template):
        if m.start() > pos:
            out.append(("t", template[pos:m.start()]))
        key = m.group(1)
        v = slots.get(key)
        if key == "op" and isinstance(v, dict):
            t2, s2 = op_template(lang, v)
            out += [("w" if k == "t" else k, v) for k, v in render(lang, t2, s2)]  # op words: neutral tone
        elif key == "fruit":
            out.append(("w", fruit_name(v) if fruit_name else str(v)))  # a word said in a neutral tone
        elif key in NUMBER_SLOTS and v is not None:
            out.append(("num", int(v)))
        else:
            out.append(("t", str(v if v is not None else "")))
        pos = m.end()
    if pos < len(template):
        out.append(("t", template[pos:]))
    # each fixed piece stays separate (it is one recorded clip with no key); drop empty ones
    return [(k, v.strip() if k != "num" else v) for k, v in out if k == "num" or v.strip()]


def text_of(pieces: list) -> str:
    return " ".join(str(v) for _, v in pieces if str(v).strip()).replace(" ,", ",").replace(" .", ".").replace(" ।", "।") \
        .replace(" !", "!").replace(" ?", "?").replace(" …", "…")


def line(lang: str, situation: str, i: int) -> str:
    variants = LINES.get(lang, LINES["en-IN"])[situation]
    return variants[i % len(variants)]


def all_pieces():
    """(text, lang, pace, pitch, temperature) for every fixed piece of every line, every fruit name
    and operation word, and every number 0-200: what the keyless app needs to join any line from
    recorded clips (python -m backend.pregen --maths)."""
    from .math_puzzles import FRUIT_NAMES
    out = []
    for lang, sits in LINES.items():
        for sit, variants in sits.items():
            for v in variants:
                for t in _SLOT.split(v)[0::2]:
                    t = t.strip()
                    if t.strip(" ,.।!?…"):
                        out.append((t, lang, *clip_tone("t", sit)))
        for w in OPS[lang].values():
            for t in _SLOT.split(w)[0::2]:
                t = t.strip()
                if t.strip(" ,.।!?…"):
                    out.append((t, lang, *clip_tone("w", None)))
        for names in FRUIT_NAMES.values():
            out.append((names[lang], lang, *clip_tone("w", None)))
        for n in range(201):
            out.append((str(n), lang, *clip_tone("num", None)))
    return list(dict.fromkeys(out))


class MathCoach:
    """Picks a wording for a maths moment (coach.Coach's shuffle bag over this module's lines)."""

    def __init__(self, lang: str, seed: int = 0):
        self.lang = lang if lang in LINES else "en-IN"
        self.bag = Coach(self.lang, seed, lines=LINES, situations=SITUATIONS)

    @property
    def said(self) -> list[str]:
        return self.bag.said

    def part(self, situation: str, **slots) -> tuple:
        _, sit, i = self.bag.part(situation)
        return ("m", sit, i, slots)
