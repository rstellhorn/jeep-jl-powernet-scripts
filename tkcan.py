#!/usr/bin/python3
# GUI Can data display using tkinter

import tkinter as tk
import time
import can
import subprocess
import signal
import sys
import argparse
import queue
import math
import webbrowser
try:
    import isotp
    isotpAvailable = True
except ModuleNotFoundError:
    isotpAvailable = False

# Use parser to provide help and command line options
parser = argparse.ArgumentParser("GUI dashboard canbus data display built for 2018+ Jeep JL/JT/etc... products")
parser.add_argument('--vcan', action='store_true',
                    help='Use VCAN0 and VCAN1 for testing')
parser.add_argument('--fullscreen', '-f', action='store_true',
                    help='Enable Full Screen')
parser.add_argument('--wide', '-w', action='store_true',
                    help='Widescreen monitor layout 1920x480')
args = parser.parse_args()

# Can Interface
if args.vcan:
    canIHS = "vcan0"
    canC = "vcan1"
else:
    canIHS = "can0"
    canC = "can1"

# Gauge geometry / Page layout
if args.wide:
    howmany = 5
    gaugew = 284
    gaugeh = 420
    gaugeradius = 200
    text_font    = ("Helvetica", 20, "bold")
    tick_font    = ("Arial", 12, "bold")
    value_font   = ("Helvetica", 16, "bold")
    desc_font    = ("Helvetica", 12, "bold")
    major_len    = 18
    minor_len    = 11
    label_inset  = 28
    needle_width = 8
    tick_width = 3
    gaugemina = -230
    gaugemaxa = 280
else:
    howmany = 6
    gaugew = 180
    gaugeh = 200
    gaugeradius = 85
    text_font    = ("Helvetica", 16, "bold")
    tick_font    = ("Arial", 7, "bold")
    value_font   = ("Helvetica", 10, "bold")
    desc_font    = ("Helvetica", 8, "bold")
    major_len    = 11
    minor_len    = 7
    label_inset  = 18
    needle_width = 5
    tick_width = 3
    gaugemina = -230
    gaugemaxa = 280


# Initialize variables
canFilter = list()
shutting_down = False
backgroundcolor = 'black'
textcolor = 'light grey'
currentPage = 1
cam = None
dump = None
batterybars = []
batterytexts = []
batterylabelsdrawn = []
oldpstemp = None
oldrpm = 0
oldxfer = None
oldtilt = 0.0
oldroll = 0.0
oldiat = None
oldcoolant = None
oldoiltemp = None
oldoilpres = None
oldboost = None
oldbaro = 0
oldbatterytemps = [0] * 18
oldbatterycurrent = None
packvoltage = None
cellvoltages = [0.0] * 96
avgcellvoltage = 0.0
mincellvoltage = 0.0
maxcellvoltage = 0.0
celldelta = 0.0
horizoncanvas = None
horizonline = None
pitchtext = None
rolltext = None
filteredRoll = 0.0
filteredTilt = 0.0
oldcurrentgear = None
oldinputrpm = 0
oldacmode = None
oldevaptemp = None
oldrecirc = None
dark_mode = None
olddimmer = 0
oldignition = 0
packavg = [0.0] * 8
packlabels = []
oldgps = [0] * 2
gaugecanvases = []
gaugeovals = []
gaugelabels = []
gaugeneedles = []
gaugemins = []
gaugemaxs = []
gaugeyellows = []
gaugereds = []
oldtires = [0] * 4
tirefillset = [None] * 4
oldtranstemp = None
gaugelastvalues = []      # [(last0, last1), ...]

# UDS command variables
diag = [0x10, 0x03]
tester = [0x3E, 0x00]
honkon = [0x2F, 0xD0, 0xAD, 0x03, 0x01]
nohonk = [0x2F, 0xD0, 0xAD, 0x03, 0x00]
vin = [0x22, 0xF1, 0x90]
dtccount = [0x19, 0x01, 0x09]
dtclist = [0x19, 0x02, 0x09]
wakeup = can.Message(data=[0x07, 0, 0, 0, 0, 0, 0, 0], is_extended_id=False, arbitration_id=0x2D3, channel="can1")

# defined types to process the data. x = can message , a = byte 1 , b = byte 2
def raw8(x,a): #Raw decimal 8 bit
    return(x[a])

def raw16(x,a,b): #Raw decimal 16 bit
    return((x[a]<<8) + x[b])

def volt(x,a): #Battery Volts
    return(x[a] / 10)

def temp(x,a): #Oil temperature in F
    return(round(((x[a] - 40) * (9 / 5)) + 32))

def transtemp(x,a): #Transmission temperature in F
    return(round(((x[a] - 50) * (9 / 5)) + 32))

def tilt(x,a,b): #Angle in Degrees
    return(round(((x[a]<<8) + x[b] - 2048) / 10))

def rpm(x,a,b):
    if x[a] == 0xFF:
        return(0)
    return((x[a]<<8) +  x[b])

def mph(x,a,b):
    return(round(((x[a]<<8) + x[b]) / 200,1))

def psi(x,a): #Oil Pressure in PSI
    return(round(((x[a] * 4) * 0.145038)))

def tpsi(x,a): #Oil Pressure in PSI
    return(math.floor(((x[a] * 7) * 0.145038)))

def steer(x,a,b): #Steering angle
    return(((x[a]<<8) + x[b]) - 0x1000)

def pstemp(x,a): #Power Steering pump temperature in F
    return(round(((x[a] * (9 / 5)) + 32)))

def boost(x,a,b): #MAP and Boost normalized and combined in PSI
    mapl = round((x[a] - oldbaro) * 0.145038)
    mapt = round((((x[b] * 0.8) + 94.6) - oldbaro) * 0.145038)
    if mapl > 0:
        return(mapt)
    else:
        return(mapl)

def baro(x,a): #Barometer in KPA
    return(x[a])

def gear(x,a): #Transmission gear selection
    GEARS = {
        0x4E: "N",
        0x52: "R",
        0x31: "1",
        0x32: "2",
        0x33: "3",
        0x34: "4",
        0x35: "5",
        0x36: "6",
        0x37: "7",
        0x38: "8",
        0x50: "P",
        0x44: "D"
        }
    return GEARS.get(x[a], f"{x[a]:x}")

def curgear(x,a): #Transmission gear selection
    GEARS = {
        0x11: "1",
        0x22: "2",
        0x33: "3",
        0x44: "4",
        0x55: "5",
        0x66: "6",
        0x77: "7",
        0x88: "8",
        0xDD: "P",
        0x00: "N",
        0xBB: "R",
        0xB0: "R",
        }
    return GEARS.get(x[a], f"{x[a]:x}")

def xfer(x,a): #Transfer Case gear selection
    XFERS = {
        0x00: "2H",
        0x02: "N",
        0x10: "4H",
        0x20: "N",
        0x40: "4L",
        0x80: "XX",
        }
    return XFERS.get(x[a], f"{x[a]:x}")

def batterycurrent(x,a): #4xe HV battery pack current
    raw = ((x[a] << 8) | x[a+1])
    return(round((((raw * 0.05) - 255) * 2) ,1))

def cellvoltage(x,a): #4xe HV Battery pack individual cell voltage
    raw = ((x[a] << 8) | x[a+1])
    return(round(raw / 1000.0, 3))

def acmode(x,a): #Air Conditioning selection
    MODE = {
        0x00: "Off",
        0x01: "Vent",
        0x03: "AC",
        0x07: "Defrost",
        0x23: "Max AC"
        }
    return MODE.get(x[a], f"{x[a]:x}")

def gpstrans(x,a): #Gps data transformation
    return(x)

def can36c_to_wgs84(x):
    """
    payload = 8-byte CAN data from ID 0x36C
    returns (lat, lon)
    """
    lat_raw = int.from_bytes(x[0:4], "little")
    lon_raw = int.from_bytes(x[4:8], "little")

    lat = lat_raw * 360.0 / 2**32 - 90.0
    lon = lon_raw * 360.0 / 2**32 - 180.0

    return lat, lon

# Display Functions
def newrpm(lrpm, gauge=None):
    global oldrpm
    if lrpm == 65535:
      lrpm = 0
    if lrpm != oldrpm:
      oldrpm = lrpm
      if gauge is not None:
          updategauge(gauge, lrpm)
      
def newmph(lmph):
    if str(lmph) != text1label["text"]:
      text1label["text"] = str(lmph)

def newbattv(lbattv):
    if str(lbattv) != text2label["text"]:
      text2label["text"] = str(lbattv)

def newgear(lgear):
    if str(lgear) != text3label["text"]:
        text3label["text"] = str(lgear)

def newxfer(lxfer):
    global oldxfer
    if lxfer != oldxfer:
        oldxfer = lxfer

def newpstemp(lpstemp, gauge=None):
    global oldpstemp
    if lpstemp != oldpstemp:
      text8label["text"] = str(lpstemp)
      if gauge is not None:
          updategauge(gauge, lpstemp)
      oldpstemp = lpstemp

def newtranstemp(ltranstemp, gauge=None):
    global oldtranstemp
    if ltranstemp != oldtranstemp:
      if gauge is not None:
          updategauge(gauge, ltranstemp)
      oldtranstemp = ltranstemp

def newiat(liat, gauge=None):
    global oldiat
    if liat != oldiat:
      text9label["text"] = str(liat)
      if gauge is not None:
          updategauge(gauge, liat)
      oldiat = liat

def newcoolant(lcoolant, gauge=None):
    global oldcoolant
    if lcoolant != oldcoolant:
      text7label["text"] = str(lcoolant)
      if lcoolant >= 240:
          color = 'red'
      else:
          color = None
      if gauge is not None:
          updategauge(gauge, lcoolant, color)
      oldcoolant = lcoolant

def newoiltemp(loiltemp, gauge=None):
    global oldoiltemp
    if loiltemp != oldoiltemp:
      text11label["text"] = str(loiltemp)
      if gauge is not None:
          updategauge(gauge, loiltemp)
      oldoiltemp = loiltemp

def newoilpres(loilpres, gauge=None):
    global oldoilpres
    if loilpres != oldoilpres:
      text12label["text"] = str(loilpres)
      if gauge is not None:
          updategauge(gauge, loilpres)
      oldoilpres = loilpres

def newtilt(ltilt):
    global oldtilt
    global filteredTilt
    FILTER = 0.05 # 0.10 = smoother, 0.25 = more responsive
    filteredTilt += FILTER * ((ltilt * -1) - filteredTilt)
    if filteredTilt != oldtilt:
       oldtilt = filteredTilt
       updatehorizon()

def newroll(lroll):
    global oldroll
    global filteredRoll
    FILTER = 0.05 # 0.10 = smoother, 0.25 = more responsive
    filteredRoll += FILTER * ((lroll) - filteredRoll)
    if filteredRoll != oldroll:
       oldroll = filteredRoll
       updatehorizon()

def newboost(lboost, gauge=None):
    global oldboost
    if lboost != oldboost:
      text10label["text"] = str(lboost)
      if gauge is not None:
          updategauge(gauge, lboost)
      oldboost = lboost

def newbaro(lbaro):
    global oldbaro
    oldbaro = lbaro

def newcurrentgear(lcurrentgear):
    global oldcurrentgear
    if oldcurrentgear != lcurrentgear:
        oldcurrentgear = lcurrentgear
        text4label["text"] = str(lcurrentgear)

def newinputrpm(linputrpm, gauge=None):
    global oldinputrpm
    if oldinputrpm != linputrpm:
        oldinputrpm = linputrpm
        if gauge is not None:
            updategauge(gauge, linputrpm)

def newbatterytemp(index, value):
    global oldbatterytemps
    global packtempmin
    global packtempmax
    global packtempavg
    global packtempdelta
    if oldbatterytemps[index] != value:
        oldbatterytemps[index] = value
        validtemps = [t for t in oldbatterytemps if t > 0]
        batteryframe.itemconfig(
            batterytexts[index],
            text=f"{value}°")
        low_t = 50
        high_t = 160
        clipped = max(low_t, min(high_t, value))
        height = int((clipped - low_t) * 2)
        color = "green"
        if value > 89:
            color = "yellow"
        if value > 99:
            color = "orange"
        if value > 109:
            color = "red"
        x = 20 + (index * 41)
        batteryframe.coords(
            batterybars[index],
            x,
            320 - height,
            x + 30,
            320)
        batteryframe.itemconfig(
            batterybars[index],
            fill=color)
        batteryframe.coords(
            batterytexts[index],
            x + 22,
            305 - height)
        if len(validtemps) == 18:
            packmin = min(validtemps)
            packmax = max(validtemps)
            packavg = round(sum(validtemps) / len(validtemps), 1)
            packdelta = packmax - packmin
            text5label["text"] = str(packmax)

def newbatterykw():
    global oldbatterycurrent
    global packvoltage
    if packvoltage is None or oldbatterycurrent is None:
        return
    livekw = round(
        (packvoltage * oldbatterycurrent) / 1000,
        1)
    text6label["text"] = str(livekw)

def newbatterycurrent(lbatterycurrent):
    global oldbatterycurrent
    if lbatterycurrent != oldbatterycurrent:
        oldbatterycurrent = lbatterycurrent
        newbatterykw()

def newacmode(lacmode):
    global oldacmode
    if lacmode != oldacmode:
        oldbacmode = lacmode
        actext1label["text"] = str(lacmode)

def newrecirc(lrecirc):
    global oldrecirc
    if lrecirc != oldrecirc:
        oldrecirc = lrecirc
        actext3label["text"] = f"{lrecirc:#04x}"

def newevaptemp(levaptemp):
    global oldevaptemp
    if levaptemp != oldevaptemp:
        oldevaptemp = levaptemp
        actext2label["text"] = str(levaptemp)

def newdimmer(ldimmer):
    global olddimmer
    global dark_mode
    if olddimmer != ldimmer:
        olddimmer = ldimmer
        if ldimmer == 0:
            if dark_mode:
                print("Dimmer off")
                toggleDark()
        else:
            if not dark_mode:
                print("Dimmer on")
                toggleDark()

def newignition(lignition):
    global oldignition
    if oldignition != lignition:
        oldignition = lignition
        if lignition == 0:
            print("Activating Screensaver")
            try:
                subprocess.call(['xscreensaver-command', '-activate'])
            except:
                print('No Screensaver Available -activate')
        else:
            print("Deactivating Screensaver")
            try:
                subprocess.call(['xscreensaver-command', '-deactivate'])
            except:
                print('No Screensaver Available -deactivate')
            

def newcellvoltage(index, value):
    global avgcellvoltage
    global packvoltage
    global mincellvoltage
    global maxcellvoltage
    if cellvoltages[index] is not value:
        cellvoltages[index] = value
        validcells = [
            v for v in cellvoltages
            if 2.0 < v < 4.5
            ]
        if len(validcells) > 0:
            avgcellvoltage = round(
                sum(validcells) / len(validcells),
                3)
            mincellvoltage = round(min(validcells), 3)
            maxcellvoltage = round(max(validcells), 3)
        if len(validcells) == 96:
            lpackvoltage = round(
                sum(validcells),
                1)
            if packvoltage is not lpackvoltage:
                packvoltage = lpackvoltage
                newbatterykw()
    if index == 95:
        updatepackvoltages()

def newgps(lgps):
    global oldgps
    textgps = str()
    for i in lgps:
        textgps += f"{i} " ""
    #print(textgps)
    oldgps[0] = lgps[0]
    oldgps[1] = lgps[1]  
    actext4label["text"] = round(oldgps[0],5)
    actext5label["text"] = round(oldgps[1],5)

def newtire(index,value):
    global oldtires
    global tirefillset
    if oldtires[index] != value:
        oldtires[index] = value
        print(index, value)
        if tirefillset[index]:
            if value >= tirefillset[index]:
                print(value, tirefillset[index])
                honk(index + 1)
                tirefillset[index] = None
                fillremain = 0
                for i in range(4):
                    if tirefillset[i] is not None:
                        fillremain += 1
                if fillremain == 0:
                    btn_set.config(text="enable")
                    tirelabel.config(bg=backgroundcolor, activebackground=backgroundcolor)
        

def updategauge(gauge, value, color=None):
    """
    Update a gauge needle (0-based).
    Warning colour latches until BOTH needles are clear.
    """
    if isinstance(gauge, (list, tuple)):
        g_num, n_idx = gauge[0], gauge[1]
    else:
        g_num, n_idx = gauge, 0

    if not (0 <= g_num < howmany) or n_idx not in (0, 1):
        return

    index = g_num

    labels  = gaugelabels[index]
    needles = gaugeneedles[index]
    mins    = gaugemins[index]
    maxs    = gaugemaxs[index]
    yellows = gaugeyellows[index]
    reds    = gaugereds[index]

    if labels[n_idx] is None or needles[n_idx] is None:
        return

    # ----- geometry helpers -----
    cx = gaugew / 2
    cy = gaugeh / 2
    half_w = gaugew / 2
    half_h = gaugeh / 2

    def edge_point(angle_deg, inset=0.0):
        angle = math.radians(angle_deg)
        dx = math.cos(angle)
        dy = math.sin(angle)
        tx = half_w / abs(dx) if abs(dx) > 1e-6 else float("inf")
        ty = half_h / abs(dy) if abs(dy) > 1e-6 else float("inf")
        t = min(tx, ty) - inset
        return cx + t * dx, cy + t * dy

    # ----- update this needle -----
    minimum = mins[n_idx]
    maximum = maxs[n_idx]

    clipped = max(minimum, min(maximum, value))
    angle = gaugemina + (gaugemaxa * (clipped - minimum) / (maximum - minimum))

    gaugecanvases[index].itemconfig(labels[n_idx], text=str(value))
    x_end, y_end = edge_point(angle, inset=0)
    gaugecanvases[index].coords(needles[n_idx], cx, cy, x_end, y_end)

    # Remember the latest value for this needle
    last = list(gaugelastvalues[index])
    last[n_idx] = value
    gaugelastvalues[index] = tuple(last)

    # ----- Decide face colour from BOTH needles -----
    if color is not None:
        face_color = color
    else:
        face_color = None
        worst = 0          # 0=normal, 1=yellow, 2=red

        for i in (0, 1):
            if labels[i] is None:
                continue
            v = gaugelastvalues[index][i]
            if v is None:
                continue
            y = yellows[i]
            r = reds[i]

            if r is not None and v >= r:
                worst = max(worst, 2)
            elif y is not None and v >= y:
                worst = max(worst, 1)

        if worst == 2:
            face_color = "#FF4444"      # red
            text_color = 'black'
        elif worst == 1:
            face_color = "#FFCC00"      # yellow
            text_color = 'black'
        else:
            face_color = backgroundcolor
            text_color = textcolor

    gaugecanvases[index].configure(bg=face_color)
    gaugecanvases[index].itemconfigure('gauge_text', fill=text_color)

    # Keep needle colours stable
    if needles[0] is not None:
        gaugecanvases[index].itemconfig(needles[0], fill="red")
    if needles[1] is not None:
        gaugecanvases[index].itemconfig(needles[1], fill="blue")

def updatehorizon():
    global oldtilt, oldroll

    cx = gaugew / 2
    cy = gaugeh / 2
    half_w = gaugew / 2
    half_h = gaugeh / 2

    # How far the horizon line can move (keep it on screen)
    pitchscale = min(half_h * 0.7 / 20, 2.0)   # scale so ±20° stays visible
    length = min(half_w, half_h) * 0.95         # almost full width

    p = max(-20, min(20, oldtilt))
    yc = cy - p * pitchscale

    theta = math.radians(oldroll)
    dx = length * math.cos(theta)
    dy = length * math.sin(theta)

    x1 = cx - dx
    y1 = yc + dy
    x2 = cx + dx
    y2 = yc - dy

    # Colour based on the larger of pitch or roll
    angle = max(abs(oldtilt), abs(oldroll))
    if angle < 15:
        color = "lime"
    elif angle < 25:
        color = "#FFCC00"      # yellow (matches other gauges)
    elif angle < 35:
        color = "orange"
    else:
        color = "#FF4444"      # red (matches other gauges)

    horizoncanvas.coords(horizonline, x1, y1, x2, y2)
    horizoncanvas.itemconfig(horizonline, fill=color)

    # Update the numeric readouts
    horizoncanvas.itemconfig(pitchtext, text=f"{abs(round(oldtilt))}°")
    horizoncanvas.itemconfig(rolltext,  text=f"{abs(round(oldroll))}°")

def updatepackvoltages():
    global packavg
    for pack in range(8):
        start = pack * 12
        end = start + 12
        vals = cellvoltages[start:end]
        if vals:
            #avg = sum(vals) / len(vals)
            avg = sum(vals)
            packavg[pack] = round(avg,1)
            packlabels[pack].config(text=f"{packavg[pack]:.1f}")


# list of can ID's and details to monitor in this order:
# (ID, Channel, [("description", decoder, callback, (byte1, byte2), (gauge, needle), min, max, yellow warning, red warning)])
monitorlist=[
    (0x2C2, canIHS,
        [("Batt V", volt, newbattv, (2,), None, None, None, None, None)]),

    (0x02B, canC,
        [("Roll", tilt, newroll, (0,1), None, None, None, None, None),
         ("Tilt", tilt, newtilt, (2,3), None, None, None, None, None)]),

    (0x322, canIHS,
        [("RPM", rpm, newrpm, (0,1), (4,0), 0, 7000, 6000, 7000),
         ("MPH", mph, newmph, (2,3), None, None, None, None, None)]),

    (0x127, canC,
        [("IAT", temp, newiat, (0,), (3,1), 50, 250, None, None),
         ("Coolant", temp, newcoolant, (1,), (0,0), 50, 300, 120, 250),
         ("BARO", baro, newbaro, (2,), None, None, None, None, None)]),

    (0x13D, canC,
        [("Oil Temp", temp, newoiltemp, (3,), (0,1), 50, 300, 230, 250),
         ("Oil Pres", psi, newoilpres, (2,), 1, 0, 80, None, None)]),

    (0x093, canC,
        [("Gear", gear, newgear, (2,), None, None, None, None, None)]),

    (0x277, canC,
        [("Transfer", xfer, newxfer, (0,), None, None, None, None, None)]),

    (0x128, canC,
        [("PS Temp", pstemp, newpstemp, (1,), (3,0), 50, 250, 180, 200)]),

    (0x125, canC,
        [("Trans T", transtemp, newtranstemp, (1,), 2, 50, 300, 200, 250)]),

    (0x081, canC,
        [("MAP", boost, newboost, (2,4), (5,1), -35, 35, None, None)]),

    (0x4A0, canC,
        [("Temp1", temp, lambda v: newbatterytemp(0, v), (0,), None, None, None, None, None),
         ("Temp2", temp, lambda v: newbatterytemp(1, v), (1,), None, None, None, None, None),
         ("Temp3", temp, lambda v: newbatterytemp(2, v), (2,), None, None, None, None, None),
         ("Temp4", temp, lambda v: newbatterytemp(3, v), (3,), None, None, None, None, None),
         ("Temp5", temp, lambda v: newbatterytemp(4, v), (4,), None, None, None, None, None),
         ("Temp6", temp, lambda v: newbatterytemp(5, v), (5,), None, None, None, None, None)]),

    (0x4A1, canC,
        [("Temp7", temp, lambda v: newbatterytemp(6, v), (0,), None, None, None, None, None),
         ("Temp8", temp, lambda v: newbatterytemp(7, v), (1,), None, None, None, None, None),
         ("Temp9", temp, lambda v: newbatterytemp(8, v), (2,), None, None, None, None, None),
         ("Temp10", temp, lambda v: newbatterytemp(9, v), (3,), None, None, None, None, None),
         ("Temp11", temp, lambda v: newbatterytemp(10, v), (4,), None, None, None, None, None),
         ("Temp12", temp, lambda v: newbatterytemp(11, v), (5,), None, None, None, None, None)]),

    (0x4A2, canC,
        [("Temp13", temp, lambda v: newbatterytemp(12, v), (0,), None, None, None, None, None),
         ("Temp14", temp, lambda v: newbatterytemp(13, v), (1,), None, None, None, None, None),
         ("Temp15", temp, lambda v: newbatterytemp(14, v), (4,), None, None, None, None, None),
         ("Temp16", temp, lambda v: newbatterytemp(15, v), (5,), None, None, None, None, None),
         ("Temp17", temp, lambda v: newbatterytemp(16, v), (6,), None, None, None, None, None),
         ("Temp18", temp, lambda v: newbatterytemp(17, v), (7,), None, None, None, None, None)]),

    (0x485, canC,
        [("BatteryCurrent", batterycurrent, newbatterycurrent, (0,), None, None, None, None, None)]),

    (0x085, canC,
        [("CurrentGear", curgear, newcurrentgear, (1,), None, None, None, None, None),
         ("InputRPM", rpm, newinputrpm, (5,6), (4,1), 0, 7000, None, None)]),

    (0x230, canIHS,
        [("ACmode", acmode, newacmode, (0,), None, None, None, None, None),
         ("UnknTemp", temp, newevaptemp, (1,), None, None, None, None, None),
         ("Unknown", raw8, newrecirc, (3,), None, None, None, None, None)]),

    (0x291, canC,
        [("Dimmer", raw8, newdimmer, (6,), None, None, None, None, None)]),

    (0x077, canC,
        [("Ignition", raw8, newignition, (0,), None, None, None, None, None)]),

    (0x296, canC,
        [("Tire1", tpsi, lambda v: newtire(0, v), (3,), None, None, None, None, None),
         ("Tire2", tpsi, lambda v: newtire(1, v), (4,), None, None, None, None, None),
         ("Tire3", tpsi, lambda v: newtire(2, v), (5,), None, None, None, None, None),
         ("Tire4", tpsi, lambda v: newtire(3, v), (6,), None, None, None, None, None)]),

    (0x36C, canIHS,
        [("GPS", can36c_to_wgs84, newgps, (), None, None, None, None, None)])
    ]

for canid in range(0x487, 0x49F):
    basecell = (canid - 0x487) * 4
    monitorlist.append(
        (canid, canC,
         [
          (f"Cell{basecell}", cellvoltage,
           lambda v, i=basecell: newcellvoltage(i, v),
           (0,), None, None, None, None, None),
          (f"Cell{basecell+1}", cellvoltage,
           lambda v, i=basecell+1: newcellvoltage(i, v),
           (2,), None, None, None, None, None),
          (f"Cell{basecell+2}", cellvoltage,
           lambda v, i=basecell+2: newcellvoltage(i, v),
           (4,), None, None, None, None, None),
          (f"Cell{basecell+3}", cellvoltage,
           lambda v, i=basecell+3: newcellvoltage(i, v),
           (6,), None, None, None, None, None)
         ]))


# tk.Button commands
def maxac():
  maxaccmd = can.Message(data=[0x80, 0, 0, 0, 0, 0], is_extended_id=False, arbitration_id=0x342, channel=canIHS)
  bus.send(maxaccmd, timeout=1)

def synchvac():
  synchvaccmd = can.Message(data=[0, 0, 0, 0x04, 0], is_extended_id=False, arbitration_id=0x342, channel=canIHS)
  bus.send(synchvaccmd, timeout=1)

def cantpmsg(x):
    if isotpAvailable:
        tpstack.send(x,0,1)
        while tpstack.transmitting():
            time.sleep(0.005)
        return(tpstack.recv(block=True, timeout=5.0))

def honk(times=1):
    if isotpAvailable:
        try:
            tpstack.set_address(bcmaddr)
            tpstack.start()
            tpbus.send(wakeup, timeout=1)
            print(cantpmsg(bytes(diag)).hex(' '))
            while times > 0:
                print("Honk")
                print(cantpmsg(bytes(honkon)).hex(' '))
                print(cantpmsg(bytes(nohonk)).hex(' '))
                times -= 1
                if times > 0:
                    time.sleep(.2)
                    print("Tester Present")
                    print(cantpmsg(bytes(tester)).hex(' '))
            tpstack.stop()
        except:
            print("ISO-TP Error")
                
def gpslink():
    webbrowser.open(f"https://www.google.com/maps/search/?api=1&query={oldgps[0]},{oldgps[1]}")

def tireincrease():
    tireset.set(tireset.get() + 1)
def tiredecrease():
    tireset.set(tireset.get() - 1)
def tireenable():
    global tirefillset
    for i in range(4):
        if tirefillset[i] is not None:
            for t in range(4):
                tirefillset[t] = None
            btn_set.config(text="enable")
            tirelabel.config(bg=backgroundcolor, activebackground=backgroundcolor)
            return
    for i in range(4):
        tirefillset[i] = tireset.get()
    btn_set.config(text="disable")
    tirelabel.config(bg="yellow", activebackground="yellow")

def togglePage(page):
    global currentPage
    global cam
    gaugeframe.pack_forget()
    acframe.pack_forget()
    batteryframe.pack_forget()
    #batterybutton.config(relief=RAISED, bg=backgroundcolor, activebackground=backgroundcolor)
    #acbutton.config(relief=RAISED, bg=backgroundcolor, activebackground=backgroundcolor)
    #cambutton.config(relief=RAISED, bg=backgroundcolor, activebackground=backgroundcolor)
    if page == currentPage: # Return to Gauge page
        currentPage = 1
        if cam:
            cam.terminate()
            cam = None
            if olddimmer == 0:
                toggleDark()
        gaugeframe.pack(side=tk.TOP, fill="x")
    elif page == 2: # Show Battery Page
        currentPage = 2
        batteryframe.pack(side=tk.TOP, fill="both", expand=True)
        #batterybutton.config(relief=SUNKEN, bg="yellow", activebackground="yellow")
    elif page == 3: # Show AC Page
        currentPage = 3
        acframe.pack(side=tk.TOP, fill="both", expand=True)
        #acbutton.config(relief=SUNKEN, bg="yellow", activebackground="yellow")
    elif page == 4: # Show Camera
        try:
            cam = subprocess.Popen(["rpicam-vid", "-t", "0", "-f", "--width", "800", "--height", "480", "--rotation", "180", "--hdr", "-op", "200"])
        except:
            print("No Camera")
            cam = None
            togglePage(1)
        else:
            camstatus = cam.poll()
            if camstatus is None:
                currentPage = 4
                toggleDark()
                #cambutton.config(relief=SUNKEN, bg="yellow", activebackground="yellow")
    else:
        currentPage = 1
        gaugeframe.pack(side=tk.TOP, fill="x")

def toggleDark():
    global dark_mode
    global backgroundcolor
    if dark_mode == True:
        dark_mode = None
    else:
        dark_mode = True


# Subprocess functions - executes external commands
def blankscreen():
    try:
        subprocess.call(['xscreensaver-command', '-activate'])
    except:
        print('No Screensaver Available')

def candump():
    global dump
    if dump:
        dump.terminate()
        dump = None
        dumpbutton.config(relief=RAISED, bg=backgroundcolor, activebackground=backgroundcolor)
    else:
        dump = subprocess.Popen(["candump", "-l", "any", "-n", "1000000", "-T", "1000"])
        dumpbutton.config(relief=SUNKEN, bg="yellow", activebackground="yellow")

def quitprogram(): # Correctly and cleanly close this program
    global notifier
    global bus
    global dump
    global cam
    global root
    global shutting_down
    global queue_after
    shutting_down = True
    notifier.stop(timeout = 1)
    bus.shutdown()
    root.after_cancel(queue_after)
    if dump:
        dump.terminate()
    if cam:
        cam.terminate()
    try:
        root.quit()
    except:
        root.destroy()
    sys.exit(0)


# display configuration
def setupgauges():
    """Square gauges with optional second needle + yellow/red warning thresholds (0-based)."""
    gaugecanvases.clear()
    gaugeovals.clear()
    gaugelabels.clear()
    gaugeneedles.clear()
    gaugemins.clear()
    gaugemaxs.clear()
    gaugeyellows.clear()
    gaugereds.clear()

    # gaugeinfo[g] = [primary, secondary]
    gaugeinfo = [ [None, None] for _ in range(howmany) ]

    cx = gaugew / 2
    cy = gaugeh / 2
    half_w = gaugew / 2
    half_h = gaugeh / 2

    def edge_point(angle_deg, inset=0.0):
        angle = math.radians(angle_deg)
        dx = math.cos(angle)
        dy = math.sin(angle)
        tx = half_w / abs(dx) if abs(dx) > 1e-6 else float("inf")
        ty = half_h / abs(dy) if abs(dy) > 1e-6 else float("inf")
        t = min(tx, ty) - inset
        return cx + t * dx, cy + t * dy

    # ---------- Collect definitions (0-based) ----------
    for canid, channel, signals in monitorlist:
        for item in signals:
            description = item[0]
            decoder     = item[1]
            callback    = item[2]
            decoder_args= item[3]
            gauge       = item[4]
            minimum     = item[5]
            maximum     = item[6]
            yellow      = item[7] if len(item) > 7 else None
            red         = item[8] if len(item) > 8 else None

            if gauge is None:
                continue

            if isinstance(gauge, (list, tuple)):
                g_num, n_idx = gauge[0], gauge[1]
            else:
                g_num, n_idx = gauge, 0

            if 0 <= g_num < howmany and n_idx in (0, 1):
                gaugeinfo[g_num][n_idx] = (description, minimum, maximum, yellow, red)

    # ---------- Create the canvases ----------
    for number in range(howmany):          # 0 .. howmany-1
        info = gaugeinfo[number]
        primary = info[0]
        secondary = info[1]

        if primary is None and secondary is None:
            continue

        # Prefer primary for the scale, otherwise use secondary
        if primary is not None:
            description, minimum, maximum, yellow, red = primary
        else:
            description, minimum, maximum, yellow, red = secondary

        if args.wide:
            row = 1
            column = number + 1
        else:
            row = 1 if number < 3 else 2
            column = number + 1 if number < 3 else number - 2

        canvas = tk.Canvas(gaugeframe, width=gaugew, height=gaugeh,
                        bg=backgroundcolor, highlightthickness=0)
        canvas.grid(row=row, column=column, padx=3, pady=3)

        # Ticks
        divisions = 10
        for tick in range(divisions + 1):
            angle = gaugemina + tick * (gaugemaxa / divisions)
            x1, y1 = edge_point(angle, inset=1)
            length = major_len if tick % 2 == 0 else minor_len
            x2, y2 = edge_point(angle, inset=length)
            canvas.create_line(x1, y1, x2, y2, fill=textcolor, width=tick_width, tags="gauge_text")

        # Scale numbers
        for tick in range(0, divisions + 1, 2):
            value = minimum + (maximum - minimum) * tick / divisions
            angle = gaugemina + tick * (gaugemaxa / divisions)
            tx, ty = edge_point(angle, inset=label_inset)
            label = str(int(value)) if float(value).is_integer() else f"{value:.1f}"
            canvas.create_text(tx, ty, text=label, fill=textcolor,
                               font=tick_font, tags="gauge_text")

        # Primary (left / red)
        value_label = None
        needle = None
        min1 = max1 = y1 = r1 = None

        if primary is not None:
            desc1, min1, max1, y1, r1 = primary

            value_label = canvas.create_text(
                cx - half_w * 0.35, cy + half_h * 0.62,
                text="", fill=textcolor, font=value_font, tags="gauge_text")

            canvas.create_text(
                cx - half_w * 0.35, cy + half_h * 0.78,
                text=desc1, fill=textcolor, font=desc_font, tags="gauge_text")

            x_end, y_end = edge_point(gaugemina, inset=0)
            needle = canvas.create_line(
                cx, cy, x_end, y_end,
                fill="red", width=needle_width, capstyle="round")

        # Secondary (right / blue)
        value_label2 = None
        needle2 = None
        min2 = max2 = y2 = r2 = None

        if secondary is not None:
            desc2, min2, max2, y2, r2 = secondary

            value_label2 = canvas.create_text(
                cx + half_w * 0.35, cy + half_h * 0.62,
                text="", fill="light grey", font=value_font, tags="gauge_text")

            canvas.create_text(
                cx + half_w * 0.35, cy + half_h * 0.78,
                text=desc2, fill="light grey", font=desc_font, tags="gauge_text")

            x_end, y_end = edge_point(gaugemina, inset=0)
            needle2 = canvas.create_line(
                cx, cy, x_end, y_end,
                fill="blue", width=max(3, needle_width - 3), capstyle="round")

        # Store (index == gauge number because we are 0-based)
        # ----- Store everything -----
        gaugecanvases.append(canvas)
        gaugelabels.append( (value_label, value_label2) )
        gaugeneedles.append( (needle, needle2) )
        gaugemins.append( (min1, min2) )
        gaugemaxs.append( (max1, max2) )
        gaugeyellows.append( (y1, y2) )
        gaugereds.append( (r1, r2) )
        gaugelastvalues.append( (None, None) )   # last known values
        
def setuphorizondisplay(parent, row, column):
    """Artificial horizon matching the square gauge style."""
    global horizoncanvas, horizonline, pitchtext, rolltext

    cx = gaugew / 2
    cy = gaugeh / 2
    half_w = gaugew / 2
    half_h = gaugeh / 2

    horizoncanvas = tk.Canvas(
        parent,
        width=gaugew,
        height=gaugeh,
        bg=backgroundcolor,
        highlightthickness=0
    )
    horizoncanvas.grid(row=row, column=column, padx=3, pady=3)

    def edge_point(angle_deg, inset=0.0):
        angle = math.radians(angle_deg)
        dx = math.cos(angle)
        dy = math.sin(angle)
        tx = half_w / abs(dx) if abs(dx) > 1e-6 else float("inf")
        ty = half_h / abs(dy) if abs(dy) > 1e-6 else float("inf")
        t = min(tx, ty) - inset
        return cx + t * dx, cy + t * dy

    # Roll tick marks on the outer edge of the square
    for angle in range(-90, 91, 30):
        # Convert to the same coordinate system used by the other gauges
        a = angle - 90          # so 0° is at the top
        length = major_len if angle in (-90, 0, 90) else minor_len
        x1, y1 = edge_point(a, inset=1)
        x2, y2 = edge_point(a, inset=length)
        horizoncanvas.create_line(
            x1, y1, x2, y2,
            fill=textcolor, width=tick_width, tags="gauge_text"
        )

    # Center reference dot
    horizoncanvas.create_oval(
        cx-3, cy-3, cx+3, cy+3,
        fill="white", outline="black"
    )

    # Horizon line (will be moved by updatehorizon)
    horizonline = horizoncanvas.create_line(
        0, 0, 0, 0,
        fill="lime", width=8, capstyle="round"
    )

    # Pitch / Roll text at the bottom (same style as other gauges)
    pitchtext = horizoncanvas.create_text(
        cx - half_w * 0.35, cy + half_h * 0.62,
        text="", fill=textcolor, font=value_font, tags="gauge_text")

    horizoncanvas.create_text(
        cx - half_w * 0.35, cy + half_h * 0.78,
        text="Pitch", fill=textcolor, font=desc_font, tags="gauge_text")

    rolltext = horizoncanvas.create_text(
        cx + half_w * 0.35, cy + half_h * 0.62,
        text="", fill=textcolor, font=value_font, tags="gauge_text")

    horizoncanvas.create_text(
        cx + half_w * 0.35, cy + half_h * 0.78,
        text="Roll", fill=textcolor, font=desc_font, tags="gauge_text")
    
# Setup the graphics window
root = tk.Tk()
if args.wide:
    root.geometry("1920x480+0+0")
else:
    root.geometry("800x480+0+0")
root.title("This is Root")
root.protocol("WM_DELETE_WINDOW", quitprogram)
if args.fullscreen:
    root.after(1000, root.wm_attributes, '-fullscreen', 'true')
    

# Setup the button row
buttonframe=tk.Canvas(
        root,
        bg=backgroundcolor,
        highlightthickness=0)
buttonframe.pack(side=tk.RIGHT, fill="y")

#cambutton = tk.Button(
#    buttonframe, text="CAMERA", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=lambda: togglePage(4))
#cambutton.pack(side=tk.RIGHT)
acbutton = tk.Button(
    buttonframe, text="OTHER", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=lambda: togglePage(3))
acbutton.pack(side=tk.TOP)
#batterybutton = tk.Button(
#    buttonframe, text="BATTERY", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=lambda: togglePage(2))
#batterybutton.pack(side=tk.LEFT)
dumpbutton = tk.Button(
    buttonframe, text="CANDUMP", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=candump)
dumpbutton.pack()
#darkbutton = tk.Button(
#    buttonframe, text="DARK", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=toggleDark)
#darkbutton.pack(side=tk.TOP)
quitbutton = tk.Button(
    buttonframe, text="QUIT", fg="red", activeforeground="red", font=("Helvetica", "16"), highlightthickness=3, highlightbackground="grey", height=2, width=7, command=quitprogram)
quitbutton.pack()
screenoffbutton = tk.Button(
    buttonframe, text="Screen OFF", fg="red", activeforeground="red", font=("Helvetica", "16"), wraplength=100, highlightthickness=3, highlightbackground="grey", height=2, width=7, command=blankscreen)
screenoffbutton.pack()


# Setup the text row
textframe=tk.Canvas(
        root,
        bg=backgroundcolor,
        highlightthickness=0)
textframe.pack(side=tk.BOTTOM, fill="x")

text1dsc = tk.Label(textframe, text="MPH", font=text_font)
text1dsc.pack(side=tk.LEFT)
text1label = tk.Label(textframe, font=text_font, width=5)
text1label.pack(side=tk.LEFT)

text2dsc = tk.Label(textframe, text="Batt V", font=text_font)
text2dsc.pack(side=tk.LEFT)
text2label = tk.Label(textframe, font=text_font, width=5)
text2label.pack(side=tk.LEFT)

text3dsc = tk.Label(textframe, text="Select", font=text_font)
text3dsc.pack(side=tk.LEFT)
text3label = tk.Label(textframe, font=text_font, width=5)
text3label.pack(side=tk.LEFT)

text4dsc = tk.Label(textframe, text="Current", font=text_font)
text4dsc.pack(side=tk.LEFT)
text4label = tk.Label(textframe, font=text_font, width=5)
text4label.pack(side=tk.LEFT)

text5dsc = tk.Label(textframe, text="PMax", font=text_font)
text5dsc.pack(side=tk.LEFT)
text5label = tk.Label(textframe, font=text_font, width=5)
text5label.pack(side=tk.LEFT)

text6dsc = tk.Label(textframe, text="Live KW", font=text_font)
text6dsc.pack(side=tk.LEFT)
text6label = tk.Label(textframe, font=text_font, width=5)
text6label.pack(side=tk.LEFT)

textframe2=tk.Frame(root)
textframe2.pack(side=tk.BOTTOM, fill="x")

text7dsc = tk.Label(textframe2, text="CoolT", font=text_font)
text7dsc.pack(side=tk.LEFT)
text7label = tk.Label(textframe2, font=text_font, width=5)
text7label.pack(side=tk.LEFT)

text8dsc = tk.Label(textframe2, text="PsTemp", font=text_font)
text8dsc.pack(side=tk.LEFT)
text8label = tk.Label(textframe2, font=text_font, width=5)
text8label.pack(side=tk.LEFT)

text9dsc = tk.Label(textframe2, text="IAT", font=text_font)
text9dsc.pack(side=tk.LEFT)
text9label = tk.Label(textframe2, font=text_font, width=5)
text9label.pack(side=tk.LEFT)

text10dsc = tk.Label(textframe2, text="MAP", font=text_font)
text10dsc.pack(side=tk.LEFT)
text10label = tk.Label(textframe2, font=text_font, width=5)
text10label.pack(side=tk.LEFT)

text11dsc = tk.Label(textframe2, text="Oil", font=text_font)
text11dsc.pack(side=tk.LEFT)
text11label = tk.Label(textframe2, font=text_font, width=5)
text11label.pack(side=tk.LEFT)

text12dsc = tk.Label(textframe2, text="OilPres", font=text_font)
text12dsc.pack(side=tk.LEFT)
text12label = tk.Label(textframe2, font=text_font, width=5)
text12label.pack(side=tk.LEFT)


# Setup the gauge frame
gaugeframe = tk.Canvas(
        root,
        bg=backgroundcolor,
        highlightthickness=0)
gaugeframe.pack(side=tk.TOP, fill="both")

setupgauges()
#gauge7 = tk.Canvas(gaugeframe, width=gaugew, height=gaugeh)
#gauge7.grid(row=1, column=5)
#setuptachometer(gauge7,row=1, column=5)

gauge8 = tk.Canvas(gaugeframe, width=gaugew, height=gaugeh)
gauge8.grid(row=1, column=6)
setuphorizondisplay(gauge8,row=1, column=6)


# Setup battery frame
batteryframe = tk.Canvas(
    root,
    width=800,
    height=350,
    highlightthickness=0)
batteryframe.pack(side=tk.TOP, fill="both")

batterylabels = [
    label
    for canid, _, signals in monitorlist
    if 0x4A0 <= canid <= 0x4A2
    for label, _, _, _, _, _, _, _, _ in signals
]
batteryframe.create_text(
        400,
        20,
        text="4xe HV Battery Voltages",
        fill=textcolor,
        tags="text",
        font=("Helvetica", "20", "bold"))
packlabels = []
for i in range(8):
    x = 75 + (i % 8) * 90
    y = 55 + (i // 8) * 44
    # Pack title
    batteryframe.create_text(
        x,
        y,
        text=f"Pack {i+1}",
        tags="text",
        fill=textcolor,
        font=("Arial",12,"bold")
    )
    # Average voltage
    lbl = tk.Label(
        batteryframe,
        text="00.0",
        width=6,
        font=("Courier",14,"bold")
    )
    batteryframe.create_window(
        x,
        y + 24,
        window=lbl
    )
    packlabels.append(lbl)
batteryframe.create_text(
        400,
        150,
        text="4xe HV Battery Temperatures",
        fill=textcolor,
        tags="text",
        font=("Helvetica", "20", "bold"))
for i in range(18):
        x = 30 + (i * 41)
        bar = batteryframe.create_rectangle(
            x,
            280,
            x + 30,
            320,
            fill="green",
            outline="white",
            width=2)
        batterybars.append(bar)
        temptext = batteryframe.create_text(
            x + 14,
            240,
            text="0°",
            fill=textcolor,
            tags="text",
            font=("Helvetica", "10", "bold"))
        batterytexts.append(temptext)
        label = batteryframe.create_text(
            x + 8,
            320,
            text=batterylabels[i],
            fill=textcolor,
            tags="text",
            angle=45,
            font=("Helvetica", "8"))
        batterylabelsdrawn.append(label)
batteryframe.pack_forget()

# Setup the AC frame
acframe = tk.Canvas(
    root,
    width=800,
    height=350,
    highlightthickness=0)
acframe.pack(side=tk.TOP)

maxacbutton = tk.Button(
    acframe, text="MAX AC", fg="red", activeforeground="red", bg="black", activebackground="black", font=("Helvetica", "16"), height=2, width=7, command=maxac)
maxacbutton.grid(row=1, column=1)
syncacbutton = tk.Button(
    acframe, text="SYNC AC", fg="red", activeforeground="red", bg="black", activebackground="black", font=("Helvetica", "16"), height=2, width=7, command=synchvac)
syncacbutton.grid(row=1, column=2)
if args.vcan:
    gpslinkbutton = tk.Button(
        acframe, text="GPS Link", fg="red", activeforeground="red", bg="black", activebackground="black", font=("Helvetica", "16"), height=2, width=7, command=gpslink)
    gpslinkbutton.grid(row=1, column=5)

actext1dsc = tk.Label(acframe, text="ACMode", font=("Helvetica", "16"))
actext1dsc.grid(row=2, column=1)
actext1label = tk.Label(acframe, font=("Helvetica", "16"), width=5)
actext1label.grid(row=3, column=1)

actext2dsc = tk.Label(acframe, text="Unknown T", font=("Helvetica", "16"))
actext2dsc.grid(row=2, column=2)
actext2label = tk.Label(acframe, font=("Helvetica", "16"), width=5)
actext2label.grid(row=3, column=2)

actext3dsc = tk.Label(acframe, text="Unknown", font=("Helvetica", "16"))
actext3dsc.grid(row=2, column=3)
actext3label = tk.Label(acframe, font=("Helvetica", "16"), width=5)
actext3label.grid(row=3, column=3)

actext4dsc = tk.Label(acframe, text="Lat", font=("Helvetica", "16"))
actext4dsc.grid(row=2, column=4)
actext4label = tk.Label(acframe, font=("Helvetica", "16"), width=10)
actext4label.grid(row=3, column=4)

actext5dsc = tk.Label(acframe, text="Long", font=("Helvetica", "16"))
actext5dsc.grid(row=2, column=5)
actext5label = tk.Label(acframe, font=("Helvetica", "16"), width=10)
actext5label.grid(row=3, column=5)

tirefill=tk.Canvas(acframe,
    width=400,
    height=150)
tirefill.grid(row=4, column=1)
tireset = tk.IntVar(value=35)

tirelabel = tk.Label(tirefill, textvariable=tireset, font=("Arial", 24))
tirelabel.pack(pady=20)

btn_inc = tk.Button(tirefill, text="+", command=tireincrease, width=5)
btn_inc.pack(side=tk.LEFT, padx=10)

btn_dec = tk.Button(tirefill, text="-", command=tiredecrease, width=5)
btn_dec.pack(side=tk.RIGHT, padx=10)

btn_set = tk.Button(tirefill, text="enable", command=tireenable, width=10)
btn_set.pack(side=tk.RIGHT, padx=10)

honkbutton = tk.Button(tirefill, text="HONK", command=honk, width=5)
honkbutton.pack(side=tk.TOP, padx=10)

root.tk_setPalette(background=backgroundcolor, foreground=textcolor,
    activeBackground=backgroundcolor, activeForeground=textcolor)

acframe.pack_forget()

# Queue every single message received from the canbus
gui_queue = queue.Queue()

def newmsg(msg):
  if shutting_down:
   return
  for monitor in monitorlist:
   if msg.arbitration_id == monitor[0] and msg.channel == monitor[1]:
    for detail in monitor[2]:
     name, decoder, callbk, decoder_args, gauge, minimum, maximum, yellow, red = detail
     value = decoder(msg.data, *decoder_args)
     gui_queue.put((callbk, value, gauge))


# Build out the can bus filtering list. only receive messages that we care about.
for monitor in monitorlist:
 canFilter.append({"can_id": monitor[0], "can_mask": 0xFFF, "can_channel": monitor[1]})


# Define the can bus
bus = can.interface.Bus('', interface='socketcan', filter=canFilter)
notifier = can.Notifier(bus, [newmsg], loop=None)

# Define the ISO-TP stack
if isotpAvailable == True:
    tpcanfilter = [(0x504, 0xFFF, 0),
                   (0x7E8, 0xFFF, 0),
                   (0x7E9, 0xFFF, 0),
                   (0x7EC, 0xFFF, 0),
                   (0x53F, 0xFFF, 0)]
    tpbus = can.interface.Bus(canC, interface='socketcan', filter=tpcanfilter)
    tpnotifier = can.Notifier(tpbus, [], loop=None)
    params = {
         'tx_data_min_length' : 8,
         'tx_padding' : 0x00,
         'stmin' : 0xF1
    }
    bcmaddr = isotp.Address(isotp.AddressingMode.Normal_11bits, rxid=0x504, txid=0x620)
    pcmaddr = isotp.Address(isotp.AddressingMode.Normal_11bits, rxid=0x7E8, txid=0x7E0)
    tcmaddr = isotp.Address(isotp.AddressingMode.Normal_11bits, rxid=0x7E9, txid=0x7E1)
    bpcmaddr = isotp.Address(isotp.AddressingMode.Normal_11bits, rxid=0x7EC, txid=0x7E4)
    radioaddr = isotp.Address(isotp.AddressingMode.Normal_11bits, rxid=0x53F, txid=0x7BF)
    tpstack = isotp.NotifierBasedCanStack(
        tpbus,
        tpnotifier,
        address=bcmaddr,
        params=params
        )


# Forces tkinter to periodically look for external signals/interrupts and run things while in mainloop()
def check_signals():
    global dump
    global cam
    if dump: # Check if candump has closed and if so reset the button
        poll = dump.poll()
        if poll is not None:
            candump()
    if cam: # Check if raspivid has closed and if so reset the button
        poll = cam.poll()
        if poll is not None:
            togglePage(4)
    root.after(1000, check_signals)

root.after(100, check_signals)


# Process all of the queued the can messages inside tkinter mainloop()
def process_gui_queue():
    global queue_after
    while True:
        try:
            callbk, value, gauge = gui_queue.get_nowait()
        except queue.Empty:
            break
        if gauge is not None:
            callbk(value, gauge)
        else:
            callbk(value)

    queue_after = root.after(10, process_gui_queue)

queue_after = root.after(10, process_gui_queue)


# Start the tkinter mainloop and shutdown cleanly when closed
try:
    root.mainloop()
except KeyboardInterrupt:
    print("\nKeyboardInterrupt detected. Closing GUI safely...")
finally:
    quitprogram()

