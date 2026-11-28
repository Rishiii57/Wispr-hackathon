"""MYNAH's coaching voice: what she says between the words, chosen for the moment and never the same twice.

A real teacher does not repeat one sentence all session. She cheers when the child is reading
smoothly, softens after a stumble, says "almost there, just a little more" near the end, and her
voice is brighter when she praises and slower when she corrects. This module holds that voice:

  - situations: each moment MYNAH may speak in (a clean line, a streak, a comeback after a slip,
    the last line, a second slip on the same line, ...), with several wordings per language;
  - a shuffle bag per situation, so a wording comes back only after all the others were used,
    and never twice in a row;
  - a tone per situation, which becomes Sarvam Bulbul's pace, pitch and expressiveness, so the
    same voice sounds excited, warm, gentle or calm.

The engine (backend/tutor.py) decides *when* to speak and which situation it is; this module only
decides *how*. Every line is short on purpose: children start reading again while MYNAH talks.
Hindi uses feminine first-person verbs (MYNAH is a girl) and avoids gendering the child.
The Hindi and Gujarati wordings should be checked by a native-speaking teacher.
"""
import random

# tone -> (pace, pitch, temperature) for Sarvam Bulbul v4; browser speech uses pace and pitch
TONES = {
    "cheer": (1.05, 0.08, 0.85),   # bright, a little faster: praise and milestones
    "warm": (1.0, 0.0, 0.7),       # everyday teacher voice
    "gentle": (0.9, -0.04, 0.55),  # slower and softer: corrections, comfort
    "calm": (0.95, 0.0, 0.6),      # waiting, asking again
    "zip": (1.15, 0.1, 0.9),       # a one-word "wah!" while a fast reader keeps going: over in a blink
}

# situation -> tone
SITUATIONS = {
    "cheer_line": "cheer", "cheer_streak": "cheer", "cheer_fast": "cheer", "cheer_flow": "zip", "finish_fast": "cheer", "cheer_comeback": "cheer", "stanza_done": "cheer",
    "halfway": "cheer", "almost_end": "cheer", "last_line": "cheer", "finish_star": "cheer",
    "finish_effort": "warm", "word_ok": "cheer", "your_turn": "warm", "hint": "warm", "next_line": "warm",
    "go_slow": "gentle", "slip_1": "gentle", "slip_again": "gentle", "many_slips": "gentle",
    "chunk_retry": "gentle", "chunk_skip": "warm", "move_on": "warm", "gentle_model": "warm",
    "recheck": "calm", "uncertain": "calm", "take_time": "calm", "fix_earlier": "warm", "carry_on": "cheer",
    "go_ahead": "cheer", "comfort": "gentle", "sure_listen": "warm", "take_break": "calm",
}

LINES = {
    "en-IN": {
        "go_ahead": ["Yes, please go ahead! I'm listening.", "Of course! Read it all, I'm right here.",
                     "Sure! Show me, I'm listening.", "Go for it! I'm all ears.", "Yes! You read, I'll listen."],
        "comfort": ["It's okay! Learning is hard sometimes. I'm right here with you.", "No worries at all. We'll do it together.",
                    "That's alright! Even big readers get stuck. Let's go slowly.", "Don't worry, I'll help you."],
        "sure_listen": ["Of course! Listen.", "Sure, here it is again:", "Okay! Listen carefully:"],
        "take_break": ["That's okay. We can take a little break.", "Sure, let's rest for a bit. Say 'let's go' when you're ready.",
                       "Okay, a small break! I'll wait for you."],
        "fix_earlier": ["Lovely reading! Just one little fix:", "Great going! Let's fix one word quickly:",
                        "So good! One tiny fix first:"],
        "carry_on": ["Now carry on from where you stopped!", "Great! Keep going from where you were.", "Perfect! Now read on."],
        "cheer_fast": ["Wow, so fast and so clear!", "Zoom! Like a racing car!", "Fast and correct. Amazing!",
                       "Look how quickly you read that!", "So quick, and every word right!"],
        "cheer_flow": ["Wow!", "Super!", "Brilliant!", "Zoom!", "Yes!"],
        "finish_fast": ["Finished! So fast and so clear. You're a reading star!",
                        "All done, and super quick! I'm so proud of you!",
                        "Wow, you flew through it, and every word was right!"],
        "cheer_line": ["Nice!", "Lovely reading!", "Yes, that's it!", "Beautiful!", "So smooth!", "Super!"],
        "cheer_streak": ["Wow, you're reading so smoothly!", "You're on a roll! Keep going!",
                         "Line after line, all correct!", "I love how you're reading today!",
                         "Look at you go! Don't stop now!"],
        "cheer_comeback": ["See? You got it!", "Yes! That's exactly right!", "There you go! You did it!",
                           "Much better! Well done!", "You fixed it all by yourself!"],
        "stanza_done": ["Wonderful! You finished this part!", "That whole part, done! Brilliant!",
                        "Yay, one whole part finished!"],
        "halfway": ["Halfway there! You're doing great.", "We're in the middle already!", "Half done! Let's keep going."],
        "almost_end": ["We're almost at the end. Just a little more!", "Only a little left. You can do it!",
                       "Nearly there! Just a bit more.", "Almost done! Keep going!"],
        "last_line": ["Last line! Let's finish it.", "Here comes the very last line!", "One more line, and you're done!"],
        "finish_star": ["You did it! You read the whole thing beautifully!", "Hooray, all done! That was amazing reading!",
                        "Finished! I'm so proud of you!"],
        "finish_effort": ["You finished! You worked really hard today.",
                          "All done! Every time you practise, you get better.",
                          "We did it together! Well done for not giving up."],
        "word_ok": ["Yes!", "That's it!", "Perfect!", "Very nice!", "Good!", "Well said!"],
        "your_turn": ["Now you try!", "Your turn!", "Now you!", "You say it now!", "Go ahead!"],
        "hint": ["Listen...", "Here's a little help:", "It goes like this:", "The next words are:", "Psst, listen:"],
        "next_line": ["Okay, next line!", "Sure, let's go to the next line.", "Alright, on to the next one!"],
        "go_slow": ["Let's go slowly, one word at a time.", "Let's break it into small pieces.",
                    "Step by step, together."],
        "slip_1": ["Almost! Listen:", "Ooh, so close! Listen:", "Let's try that bit again:", "Nearly! Say it like this:",
                   "Hmm, listen once:"],
        "slip_again": ["No hurry. Listen carefully:", "That's okay, let's go slowly. Listen:",
                       "Tricky one! Listen once more:", "We'll get it together. Listen:"],
        "many_slips": ["Let me read it first. Listen carefully:", "Let's hear it together first:",
                       "Listen to how I read this line:"],
        "chunk_retry": ["Almost! Again:", "Listen closely:", "Once more:", "Close! Try again:"],
        "chunk_skip": ["Good try! Let's do the next one.", "That's okay, we'll practise it later. Next:",
                       "Nice effort! Moving on:"],
        "move_on": ["Good effort! We'll practise that word at the end. Let's go on.",
                    "That was a tricky one! We'll come back to it later.",
                    "Nice try! Let's keep that word for later and read on.",
                    "Don't worry, we'll practise it at the end. On we go!"],
        "gentle_model": ["Good! Just remember, this word is:", "Well read! Listen to this word once:",
                         "Nice! And this one sounds like:"],
        "recheck": ["I didn't hear that clearly. Once more:", "Say that bit again for me:", "Hmm, one more time:"],
        "uncertain": ["I didn't quite hear that. Can you read it again?", "Oops, I missed that. Read it once more?",
                      "Could you say that a little louder?"],
        "take_time": ["Take your time. I'm right here.", "No rush. I'm listening.", "It's okay, think for a moment.",
                      "Whenever you're ready, I'm here."],
    },
    "hi-IN": {
        "go_ahead": ["हाँ, बिल्कुल! पढ़ो, मैं सुन रही हूँ।", "ज़रूर! पूरा बोलो, मैं यहीं हूँ।", "हाँ हाँ, चलो पढ़ो! मैं ध्यान से सुन रही हूँ।",
                     "बहुत बढ़िया! अब तुम पढ़ो, मैं सुनती हूँ।", "हाँ, एक साथ बोलो! मैं यहीं हूँ।"],
        "comfort": ["कोई बात नहीं! सीखना कभी-कभी मुश्किल होता है। मैं तुम्हारे साथ हूँ।", "बिल्कुल चिंता मत करो, हम साथ में करेंगे।",
                    "कोई बात नहीं! बड़े-बड़े भी अटकते हैं। चलो धीरे-धीरे।", "घबराओ मत, मैं मदद करती हूँ।"],
        "sure_listen": ["हाँ ज़रूर! सुनो।", "ठीक है, फिर से सुनो:", "अच्छा! ध्यान से सुनो:"],
        "take_break": ["कोई बात नहीं। थोड़ा आराम कर लेते हैं।", "ठीक है, थोड़ा आराम करो। तैयार हो तो 'चलो' बोलना।",
                       "अच्छा, छोटा सा ब्रेक! मैं इंतज़ार करती हूँ।"],
        "fix_earlier": ["बहुत बढ़िया पढ़ा! बस एक छोटी सी बात:", "शाबाश! एक शब्द जल्दी से ठीक करें:", "बहुत अच्छे! पहले एक छोटा सा सुधार:"],
        "carry_on": ["अब वहीं से आगे पढ़ो, जहाँ छोड़ा था!", "बढ़िया! अब आगे पढ़ते चलो।", "एकदम सही! अब आगे पढ़ो।"],
        "cheer_fast": ["वाह, इतना तेज़ और इतना साफ़!", "अरे वाह, एकदम रेलगाड़ी जैसी रफ़्तार!", "तेज़ भी और सही भी, कमाल है!",
                       "देखो, कितनी जल्दी पढ़ लिया!", "इतनी जल्दी, और हर शब्द सही!"],
        "cheer_flow": ["वाह!", "शाबाश!", "बढ़िया!", "कमाल!", "सुपर!"],
        "finish_fast": ["पूरा! इतना तेज़ और इतना साफ़, तुम तो पढ़ाई के सितारे हो!", "सब हो गया, और वो भी इतनी जल्दी! मुझे बहुत गर्व है!",
                        "वाह, फटाफट पढ़ लिया, और हर शब्द सही!"],
        "cheer_line": ["बहुत बढ़िया!", "वाह, क्या बात है!", "शाबाश!", "एकदम सही!", "बहुत सुंदर पढ़ा!", "अरे वाह!"],
        "cheer_streak": ["वाह, क्या फर्राटेदार पढ़ाई है!", "एक के बाद एक, सब सही! ऐसे ही चलते रहो!",
                         "आज तो कमाल हो रहा है!", "तुम्हारी पढ़ाई सुनकर मज़ा आ गया!", "बिल्कुल सही, रुकना नहीं, पढ़ते चलो!"],
        "cheer_comeback": ["देखा? हो गया ना!", "हाँ! बिल्कुल सही!", "ये हुई ना बात!", "पहले से बहुत अच्छा! शाबाश!",
                           "देखो, तुमने ख़ुद ठीक कर लिया!"],
        "stanza_done": ["बहुत सुंदर! ये हिस्सा पूरा हो गया!", "पूरा हिस्सा पढ़ लिया! कमाल!", "वाह, एक पूरा हिस्सा ख़त्म!"],
        "halfway": ["आधा हो गया! बहुत अच्छा चल रहा है।", "हम तो आधे रास्ते पहुँच गए!", "आधा पढ़ लिया! चलो, आगे पढ़ें।"],
        "almost_end": ["बस थोड़ा सा और! हम आख़िर तक पहुँचने वाले हैं।", "अब बस थोड़ा ही बचा है!",
                       "लगभग हो गया! थोड़ा सा और।", "बस पहुँचने ही वाले हैं, चलते रहो!"],
        "last_line": ["आख़िरी पंक्ति! चलो इसे भी पढ़ लें।", "ये रही आख़िरी पंक्ति!", "बस एक पंक्ति और, फिर पूरा!"],
        "finish_star": ["पूरा हो गया! तुमने बहुत सुंदर पढ़ा!", "हुर्रे, सब पूरा! क्या शानदार पढ़ाई थी!",
                        "ख़त्म! मुझे तुम पर बहुत गर्व है!"],
        "finish_effort": ["पूरा कर लिया! आज तुमने बहुत मेहनत की।", "सब हो गया! हर बार अभ्यास से और अच्छा होगा।",
                          "हमने साथ में कर लिया! हार न मानने के लिए शाबाश!"],
        "word_ok": ["हाँ!", "बिल्कुल!", "एकदम सही!", "बहुत अच्छे!", "शाबाश!", "सही बोला!"],
        "your_turn": ["अब तुम बोलो!", "अब तुम्हारी बारी!", "अब तुम पढ़ो!", "चलो, अब तुम!", "हाँ, अब बोलो!"],
        "hint": ["सुनो...", "ये लो थोड़ी मदद:", "आगे है:", "अगले शब्द हैं:", "ज़रा सुनो:"],
        "next_line": ["ठीक है, अगली पंक्ति!", "हाँ, चलो अगली पंक्ति पर।", "अच्छा, अगली पंक्ति पढ़ते हैं!"],
        "go_slow": ["चलो धीरे-धीरे, एक-एक शब्द करके।", "चलो इसे छोटे-छोटे टुकड़ों में पढ़ते हैं।", "धीरे-धीरे, साथ में।"],
        "slip_1": ["अरे, लगभग सही! सुनो:", "बस थोड़ा सा! ऐसे बोलो:", "चलो, ये हिस्सा फिर से:", "करीब-करीब! ध्यान से सुनो:",
                   "एक बार सुनो:"],
        "slip_again": ["कोई जल्दी नहीं। ध्यान से सुनो:", "कोई बात नहीं, धीरे-धीरे। सुनो:",
                       "ये थोड़ा मुश्किल है! एक बार और सुनो:", "हम साथ में कर लेंगे। सुनो:"],
        "many_slips": ["पहले मैं पढ़ती हूँ, ध्यान से सुनो:", "पहले साथ में सुनते हैं:", "सुनो, मैं ये पंक्ति कैसे पढ़ती हूँ:"],
        "chunk_retry": ["लगभग! फिर से:", "ध्यान से सुनो:", "एक बार और:", "करीब था! फिर से बोलो:"],
        "chunk_skip": ["अच्छी कोशिश! चलो अगला।", "कोई बात नहीं, बाद में अभ्यास करेंगे। अगला:", "बढ़िया कोशिश! आगे चलें:"],
        "move_on": ["अच्छी कोशिश! इस शब्द का अभ्यास आख़िर में करेंगे।", "ये थोड़ा मुश्किल था! इसे बाद में फिर करेंगे।",
                    "बढ़िया कोशिश! ये शब्द बाद के लिए रखते हैं, आगे पढ़ें।", "चिंता मत करो, आख़िर में इसका अभ्यास करेंगे। चलो आगे!"],
        "gentle_model": ["अच्छा! बस याद रखना, ये शब्द है:", "बढ़िया पढ़ा! ये शब्द एक बार सुनो:", "शाबाश! और ये ऐसे बोलते हैं:"],
        "recheck": ["मैं ठीक से सुन नहीं पाई। एक बार और:", "ये हिस्सा फिर से बोलना:", "हम्म, एक बार और:"],
        "uncertain": ["मैं ठीक से सुन नहीं पाई। एक बार फिर से पढ़ना?", "ओह, मैं सुन नहीं पाई। एक बार और पढ़ना?",
                      "थोड़ा ज़ोर से बोलना?"],
        "take_time": ["आराम से। मैं यहीं हूँ।", "कोई जल्दी नहीं, मैं सुन रही हूँ।", "कोई बात नहीं, थोड़ा सोच लो।",
                      "जब तैयार हो, मैं यहीं हूँ।"],
    },
    "gu-IN": {
        "go_ahead": ["હા, ચોક્કસ! વાંચ, હું સાંભળું છું.", "જરૂર! આખું બોલ, હું અહીં જ છું.", "હા હા, ચાલ વાંચ! હું ધ્યાનથી સાંભળું છું.",
                     "સરસ! હવે તું વાંચ, હું સાંભળું છું.", "હા, એક સાથે બોલ! હું અહીં જ છું."],
        "comfort": ["કંઈ વાંધો નહીં! શીખવું ક્યારેક અઘરું હોય. હું તારી સાથે છું.", "જરાય ચિંતા ન કર, આપણે સાથે કરીશું.",
                    "કંઈ વાંધો નહીં! મોટા પણ અટકે છે. ચાલો ધીમે ધીમે.", "ગભરાઈશ નહીં, હું મદદ કરું છું."],
        "sure_listen": ["હા, ચોક્કસ! સાંભળ.", "સારું, ફરીથી સાંભળ:", "ભલે! ધ્યાનથી સાંભળ:"],
        "take_break": ["કંઈ વાંધો નહીં. થોડો આરામ કરી લઈએ.", "સારું, થોડો આરામ કર. તૈયાર હોય ત્યારે 'ચાલો' બોલજે.",
                       "ભલે, નાનો બ્રેક! હું રાહ જોઉં છું."],
        "fix_earlier": ["ખૂબ સરસ વાંચ્યું! બસ એક નાની વાત:", "શાબાશ! એક શબ્દ ઝટપટ સુધારીએ:", "બહુ સરસ! પહેલાં એક નાનો સુધારો:"],
        "carry_on": ["હવે જ્યાંથી છોડ્યું હતું, ત્યાંથી આગળ વાંચ!", "સરસ! હવે આગળ વાંચતા જાઓ.", "એકદમ સાચું! હવે આગળ વાંચ."],
        "cheer_fast": ["વાહ, આટલું ઝડપી અને આટલું ચોખ્ખું!", "અરે વાહ, એકદમ ટ્રેન જેવી ઝડપ!", "ઝડપી પણ અને સાચું પણ, કમાલ છે!",
                       "જો, કેટલું જલ્દી વાંચી લીધું!", "આટલું જલ્દી, અને દરેક શબ્દ સાચો!"],
        "cheer_flow": ["વાહ!", "શાબાશ!", "સરસ!", "કમાલ!", "સુપર!"],
        "finish_fast": ["પૂરું! આટલું ઝડપી અને ચોખ્ખું, તું તો વાંચનનો સિતારો છે!", "બધું થઈ ગયું, અને એ પણ આટલું જલ્દી! મને બહુ ગર્વ છે!",
                        "વાહ, ફટાફટ વાંચી લીધું, અને દરેક શબ્દ સાચો!"],
        "cheer_line": ["ખૂબ સરસ!", "વાહ, શું વાત છે!", "શાબાશ!", "એકદમ સાચું!", "બહુ સુંદર વાંચ્યું!", "અરે વાહ!"],
        "cheer_streak": ["વાહ, શું સરસ વંચાય છે!", "એક પછી એક, બધું સાચું! આમ જ આગળ!", "આજે તો કમાલ થઈ રહી છે!",
                         "તને વાંચતા સાંભળીને મજા આવી ગઈ!", "બરાબર! અટકવાનું નહીં, વાંચતા જાઓ!"],
        "cheer_comeback": ["જોયું? થઈ ગયું ને!", "હા! એકદમ સાચું!", "આ થઈ ને વાત!", "પહેલાં કરતાં ઘણું સરસ! શાબાશ!",
                           "જો, તેં જાતે સુધારી લીધું!"],
        "stanza_done": ["ખૂબ સુંદર! આ ભાગ પૂરો થયો!", "આખો ભાગ વાંચી લીધો! કમાલ!", "વાહ, એક આખો ભાગ પૂરો!"],
        "halfway": ["અડધું થઈ ગયું! બહુ સરસ ચાલે છે.", "આપણે તો અડધે પહોંચી ગયા!", "અડધું પૂરું! ચાલો, આગળ વાંચીએ."],
        "almost_end": ["બસ થોડું જ બાકી! આપણે છેલ્લે પહોંચવાના છીએ.", "હવે થોડું જ બાકી છે!", "લગભગ થઈ ગયું! થોડુંક જ વધારે.",
                       "બસ પહોંચવાના જ છીએ, ચાલતા રહો!"],
        "last_line": ["છેલ્લી પંક્તિ! ચાલો આ પણ વાંચી લઈએ.", "આ રહી છેલ્લી પંક્તિ!", "બસ એક પંક્તિ વધુ, પછી પૂરું!"],
        "finish_star": ["પૂરું થયું! તેં બહુ સુંદર વાંચ્યું!", "હુર્રે, બધું પૂરું! શું સરસ વાંચન હતું!", "પૂરું! મને તારા પર બહુ ગર્વ છે!"],
        "finish_effort": ["પૂરું કરી લીધું! આજે તેં બહુ મહેનત કરી.", "બધું થઈ ગયું! દર વખતે અભ્યાસથી વધુ સારું થશે.",
                          "આપણે સાથે કરી લીધું! હાર ન માનવા માટે શાબાશ!"],
        "word_ok": ["હા!", "બરાબર!", "એકદમ સાચું!", "ખૂબ સરસ!", "શાબાશ!", "સાચું બોલ્યા!"],
        "your_turn": ["હવે તું બોલ!", "હવે તારો વારો!", "હવે તું વાંચ!", "ચાલો, હવે તું!", "હા, હવે બોલ!"],
        "hint": ["સાંભળ...", "આ લે થોડી મદદ:", "આગળ છે:", "આગળના શબ્દો છે:", "જરા સાંભળ:"],
        "next_line": ["સારું, આગળની પંક્તિ!", "હા, ચાલો આગળની પંક્તિ પર.", "ભલે, આગળની પંક્તિ વાંચીએ!"],
        "go_slow": ["ચાલો ધીમે ધીમે, એક એક શબ્દ.", "ચાલો આને નાના ટુકડામાં વાંચીએ.", "ધીમે ધીમે, સાથે."],
        "slip_1": ["અરે, લગભગ સાચું! સાંભળ:", "બસ થોડું! આમ બોલ:", "ચાલો, આ ભાગ ફરીથી:", "લગભગ! ધ્યાનથી સાંભળ:", "એક વાર સાંભળ:"],
        "slip_again": ["કોઈ ઉતાવળ નથી. ધ્યાનથી સાંભળ:", "કંઈ વાંધો નહીં, ધીમે ધીમે. સાંભળ:", "આ થોડું અઘરું છે! એક વાર ફરી સાંભળ:",
                       "આપણે સાથે કરી લઈશું. સાંભળ:"],
        "many_slips": ["પહેલાં હું વાંચું છું, ધ્યાનથી સાંભળ:", "પહેલાં સાથે સાંભળીએ:", "સાંભળ, હું આ પંક્તિ કેવી રીતે વાંચું છું:"],
        "chunk_retry": ["લગભગ! ફરીથી:", "ધ્યાનથી સાંભળ:", "એક વાર ફરી:", "નજીક હતું! ફરીથી બોલ:"],
        "chunk_skip": ["સરસ પ્રયત્ન! ચાલો આગળનું.", "કંઈ વાંધો નહીં, પછી અભ્યાસ કરીશું. આગળ:", "સરસ કોશિશ! આગળ વધીએ:"],
        "move_on": ["સરસ પ્રયત્ન! આ શબ્દનો અભ્યાસ છેલ્લે કરીશું.", "આ થોડું અઘરું હતું! પછી ફરી કરીશું.",
                    "સરસ કોશિશ! આ શબ્દ પછી માટે રાખીએ, આગળ વાંચીએ.", "ચિંતા નહીં, છેલ્લે તેનો અભ્યાસ કરીશું. ચાલો આગળ!"],
        "gentle_model": ["સરસ! બસ યાદ રાખજે, આ શબ્દ છે:", "સરસ વાંચ્યું! આ શબ્દ એક વાર સાંભળ:", "શાબાશ! અને આ આમ બોલાય:"],
        "recheck": ["મને બરાબર સંભળાયું નહીં. એક વાર ફરી:", "આ ભાગ ફરીથી બોલજે:", "હમ્મ, એક વાર ફરી:"],
        "uncertain": ["મને બરાબર સંભળાયું નહીં. ફરીથી વાંચીશ?", "અરે, હું ચૂકી ગઈ. એક વાર ફરી વાંચીશ?", "થોડું મોટેથી બોલીશ?"],
        "take_time": ["આરામથી. હું અહીં જ છું.", "કોઈ ઉતાવળ નથી, હું સાંભળું છું.", "કંઈ વાંધો નહીં, થોડું વિચારી લે.",
                      "તૈયાર હોય ત્યારે, હું અહીં જ છું."],
    },
}


def line_text(lang: str, situation: str, i: int) -> str:
    variants = LINES.get(lang, LINES["en-IN"])[situation]
    return variants[i % len(variants)]


def tone_of(situation: str) -> tuple[float, float, float]:
    return TONES[SITUATIONS[situation]]


def all_lines():
    """(text, lang, pace, pitch, temperature) for every line: used to pre-generate the audio."""
    for lang, sits in LINES.items():
        for sit, variants in sits.items():
            pace, pitch, temp = tone_of(sit)
            for v in variants:
                yield v, lang, pace, pitch, temp


class Coach:
    """Picks a wording for a situation: every wording once before any repeats, never twice in a row."""

    def __init__(self, lang: str, seed: int = 0, lines: dict | None = None, situations: dict | None = None):
        self.lines = lines or LINES  # another lines table (the maths game's) works the same way
        self.situations = situations or SITUATIONS
        self.lang = lang if lang in self.lines else "en-IN"
        self.rng = random.Random(seed)
        self.bags: dict[str, list[int]] = {}
        self.last: dict[str, int] = {}
        self.said: list[str] = []  # situations spoken, in order (for logs and tests)

    def part(self, situation: str) -> tuple:
        n = len(self.lines[self.lang][situation])
        bag = self.bags.get(situation)
        if not bag:
            bag = list(range(n))
            self.rng.shuffle(bag)
            if n > 1 and bag[-1] == self.last.get(situation):  # no repeat across a refill
                bag[0], bag[-1] = bag[-1], bag[0]
            self.bags[situation] = bag
        i = bag.pop()
        self.last[situation] = i
        self.said.append(situation)
        return ("coach", situation, i)
