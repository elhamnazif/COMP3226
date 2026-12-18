import pandas as pd
from high_frequency_targeting_bot import Execute as hfExec, ParseTimes as hrTimes
from reservation_cycling_bot import Execute as rcExec, ParseTimes as rcTimes

"""
Mostly prints to terminal results in a nicer to read way

The general workflow is to take a function which accepts a URL that will fully run the bot
"""

BOTS = [(hfExec,hrTimes),(rcExec,rcTimes)] #The functions to run the bot (each only takes a url string) and the file parsing functions
URLS = ['http://127.0.0.1:3000','http://127.0.0.1:8080'] #The URLS to test against
NTRIALS = 20 #Number of runs to execute
INCL_TEST = False

#Run the tests
def Test():
    for url in URLS:
        for bot in BOTS:
            for n in range(NTRIALS):
                bot[0](url)

#Parse the times recorded in times.csv and times.txt in evaluation/results/raw/<bot>
#Also returns the DataFrames if you want to use it for plotting or analysis
def GetTimes():
    freqTimes = BOTS[0][1]()
    rcycTimes = BOTS[1][1]()

    ##Each bot has a unique presentation since they each have unique metrics recorded

    freqTimes = freqTimes.tail(NTRIALS*len(URLS))
    freqTimesRes = {
        URLS[0] : freqTimes[freqTimes['url'] == URLS[0]].drop(columns=['url']),
        URLS[1] : freqTimes[freqTimes['url'] == URLS[1]].drop(columns=['url'])
    }

    print("-"*25)
    print("High Frequency Targeting")
    print("-"*25)

    for dt in freqTimesRes:
        print(f"Results against {dt}")
        print(freqTimesRes[dt])
        print(f"Avg Total Time: {freqTimesRes[dt]['time'].mean()}")
        print(f"Avg Items Bought: {freqTimesRes[dt]['n_items_bought'].mean()}")
        print()
    
    rcycTimes = rcycTimes.tail(NTRIALS*len(URLS))
    rcycTimesRes = {
        URLS[0] : rcycTimes[rcycTimes['url'] == URLS[0]].drop(columns=['url']),
        URLS[1] : rcycTimes[rcycTimes['url'] == URLS[1]].drop(columns=['url'])
    }

    print("-"*25)
    print("Reservation Cycling")
    print("-"*25)

    #Success rate for reservation cycling is the number of reservations made / number of reservations available
    def succ_rate(df):
        return sum(df['bought'])/sum(df['needed'])

    for dt in rcycTimesRes:
        print(f"Results against {dt}")
        print(rcycTimesRes[dt])
        print(f"Avg Total Time: {rcycTimesRes[dt]['totalTime'].mean()}")
        print(f"Success rate: {round(succ_rate(rcycTimesRes[dt]),2)*100}%")
        print(f"Avg accounts: {rcycTimesRes[dt]['nAccs'].mean()}")
        print(f"Avg, Avg time per account: {rcycTimesRes[dt]['meanTime'].mean()}")
        print()

    return freqTimesRes, rcycTimesRes

if(__name__ == "__main__"):
    if(INCL_TEST):
        Test()
    GetTimes()