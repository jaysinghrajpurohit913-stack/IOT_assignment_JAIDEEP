# Bridge flood early warning

Bridge gauge: Greenbrier River at Hilldale, WV (USGS 03184000)
Upstream gauge: Greenbrier River at Alderson, WV (USGS 03183500)
Rain: Open-Meteo historical hourly precipitation at the bridge. Period: 2018-2020.

## Run the simulation (needs internet)
    cd sim
    pip install -r requirements.txt
    python download_data.py     # prints station names and gauge distance
    python flood_sim.py         # writes results/

Check: distance 10-50 km, at least 4 flood peaks, sensor height within 7.5 m.
Thresholds: watch = 96th, warning = 98th, danger = 99.5th percentile.
Upstream relation and Level 3 margin are fitted on the first half; the second half is the test.
A false alarm = an alert whose threshold the true level never reaches during the alert or 6 h after.

## Run the Wokwi demo
New ESP32 project on wokwi.com, then add sketch.ino, alert_logic.h, diagram.json and libraries.txt.
Start the simulation. Click the HC-SR04 to change distance (smaller = higher water).
level_m = (400 - distance_cm) / 50 : watch 225 cm, warning 200 cm, danger 150 cm.
Move slowly (under 25 cm per step), as a bigger jump is held one reading as a possible spike.
Keep the upstream pot low for normal state; turn it up to see the upstream trigger.
2 s of simulation = one 15-minute reading, so "clear after 2 hours" takes 16 s.
With the sensor untouched and the upstream pot moved, STUCK is only flagged if the stuck switch is on
or the reading is truly constant (the sketch adds a small ripple).

Hardware note: a real HC-SR04 ECHO is 5 V and needs a divider into the ESP32.
The field design uses an A01NYUB (UART) sensor, so its read function replaces readLevel().
