from time import sleep as delay
from threading import Thread
import keyboard
import sys
import os
from termcolor import colored, cprint

(KEY_INDENT, CURSOR_X_MAX, CURSOR_TAB_COUNTS, OPERATOR_DECISION_TIME, \
    KEY_DECISION_NAME, KEY_DECISION_SELECT,\
   operartion_add, operation_get) \
   = ('#i', 70, 8, '@', 'chc', 'slct', 1, 2)

TEXT_TYPE = (DIALOGE_TEXT , DECISION_TEXT, NORMAL_TEXT) = (0, 1, 2)
colors = {NORMAL_TEXT:'white',DECISION_TEXT: 'red', DIALOGE_TEXT: 'green'}

decision = None

def AwaitingUserDecision(awaiting = 5):
    global decision
    if awaiting == 0:
        decision = 1
        return
    if decision != None:
        return;
    else:
        cprint('\b\b%2d' % (awaiting), "white", "on_red", end='')
        sys.stdout.flush()
        delay(1)
        awaiting -= 1
        AwaitingUserDecision(awaiting)
        
def Write(word, type):
    global colors
    delayTime = 0.01

    # type char by char
    for character in word:
        delay(delayTime)
        print(colored(character, colors[type]) , end='')
        sys.stdout.flush()
    print(' ',end='')


if __name__ == '__main__':
    os.system("color") #enable console color text
    textType = NORMAL_TEXT
    episode = 1
    chapter = 1
    operation = None
    storyFilename = 'ep' + str(episode) + 'ch' + str(chapter) + '.txt'
    with open(storyFilename) as storyFile:
        for line in storyFile:
            cursor_x = 0
            words = line.split()
            for word in words:
                
                if word[0] == OPERATOR_DECISION_TIME:
                    if word[1:] == KEY_DECISION_NAME:
                        # write the object adding code and blah blah blah
                        operartion = operartion_add
                        textType = DECISION_TEXT

                        # what else huh?
                        break
                    elif word[1:-2] == KEY_DECISION_SELECT: # change this part i think
                            awaiting = int(word[-2:])
                        
                            decision = None
                            cprint('Remaining: %2d' % awaiting, "red", "on_white", end='')
                            #while decision == None and waiting > 0:
                            # timer counting and input handling at the same time using a thread
                            Thread(target = AwaitingUserDecision, args=(awaiting, )).start()
                            while decision == None:
                                if keyboard.is_pressed('1'):
                                    decision = 1
                                elif keyboard.is_pressed('2'):
                                    decision = 2
                            textType = NORMAL_TEXT
                            # decision algorytm to write user decision in the story line    
                            #print(decision)
                            continue
                if cursor_x >= CURSOR_X_MAX :
                    print('\n',end='')
                    cursor_x = 0
                elif word == KEY_INDENT:
                    print('\t',end='')
                    cursor_x += CURSOR_TAB_COUNTS
                else:
                    Write(word, textType)
                    cursor_x += len(word) + 1
            print('\n')

    os.system('pause')
