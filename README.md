# myCobot 280 digital twin

This is a 44-second joint-space dance for the Elephant Robotics myCobot 280 Jetson Nano. The dance opens from a poised stance, draws a broad ribbon from side to side, rolls through a wrist-led turn, then bows and returns to the opening pose.

| Score time | Movement | Gesture |
| --- | --- | --- |
| 0:00 | Unfold | An upward reach led by the shoulder |
| 0:09 | Ribbon | A sweeping figure with a counter-rotating wrist |
| 0:21 | Pirouette | A base turn that passes into the wrist and tool flange |
| 0:33 | Reverence | A forward bow, a held beat and a slow return |

## Preview the digital twin

Run from the repository root with Python 3.6 or newer. The simulator uses the Python standard library and includes its browser assets for offline playback.

```sh
python3 -m kobot serve
```

Open [the digital twin](http://127.0.0.1:8000/) in a browser with WebGL 2. Play, loop, scrub, or jump to a movement. Drag or use the camera buttons to orbit and zoom. Switch between Solid and Wireframe, or select a joint to highlight its moving CAD link. The six angle bars report the planned pose within the choreography's joint ranges. If WebGL is unavailable, the still preview, timeline, and joint readout remain available.

```sh
python3 -m kobot run
```

The dry run validates the score and reports its planned duration, peak target rate and opening pose. It leaves the serial port unopened.

## Run on the Jetson Nano

1. Secure the arm to a stable base, clear its workspace and remove any accessory or payload before the first run. Keep a person at the arm's local stop or power control. Preview all four movements before trying the routine on the bench.
2. Install the SDK on the Jetson. Close MyBlockly, ROS and other serial clients before running the controller.

   ```sh
   python3 -m pip install -r requirements-hardware.txt
   ```

3. Use the vendor's jog controls to bring the arm to **J1–J6 = `[0, -16, 28, -12, 10, 0]°`**, then close the jog client. Compare the measured joint angles with the ready pose.

   ```sh
   python3 -m kobot inspect
   ```

4. Run a supervised first pass at quarter tempo. The motors must already be powered and engaged. The runner checks controller state, confirms the arm is stationary and requires every joint to be within 4° of the opening pose.

   ```sh
   python3 -m kobot run --execute --tempo 0.25
   ```

   The default hardware tempo is `0.5` (88 seconds), while `--tempo 1` uses the preview's 44-second timing. `--speed` sets a separate SDK speed value from 1 to 30 and defaults to 20. Encoder feedback is checked throughout motion. A tracking error, malformed readback, timing stall, or Ctrl-C triggers a best-effort serial stop. Use the robot's local stop or power control if the arm fails to respond.

The default serial configuration is `/dev/ttyTHS1` at `1000000` baud, as shown in Elephant Robotics’ Jetson Nano Python example. Their first-time self-check lists `115200` for the same port. Confirm the baud rate on your unit, then pass `--baud 115200` to both `inspect` and `run` if that is how it is configured. Use `--port` to override the serial device. [Jetson joint-control example](https://docs.elephantrobotics.com/docs/mycobot_280_jn_en/3-FunctionsAndApplications/6.developmentGuide/python/3_angle.html) · [First-time self-check](https://docs.elephantrobotics.com/docs/mycobot_280_jn_en/4-SupportAndService/9.Troubleshooting/9.4-first-time-self-check.html)

### Watch measured angles during a run

```sh
python3 -m kobot run --execute --tempo 0.25 --monitor 8001
```

Open [the monitor on the Jetson](http://127.0.0.1:8001/) to see its measured joint angles. The monitor is read-only and stays open after a successful run so you can inspect the final pose. Press Ctrl-C to close it. To view it from another computer, forward the Jetson's loopback port over SSH before running the dance.

```sh
ssh -N -L 8001:127.0.0.1:8001 jetson@JETSON_HOST
```

## Model and motion

- [score.py](kobot/score.py) defines the waypoints and monotone cubic interpolation in degrees. Both players use the same cubic coefficients. Hardware streams targets at up to 10 Hz and reads joint angles about four times a second.
- Elephant Robotics specifies six axes, 280 mm working radius and 250 g effective load. The score uses a narrower angle envelope and its own target-rate cap. The 3D view uses Elephant Robotics’ Jetson Nano CAD meshes and the corresponding URDF joint transforms. Physical clearance, servo response, and timing still need validation on your mounted robot. [Product parameters](https://docs.elephantrobotics.com/docs/mycobot_280_jn_en/1-ProductInformation/2.ProductParameter/2-ProductParameters.html) · [Jetson Nano assembly](https://github.com/elephantrobotics/mycobot_ros/tree/8a2347b5db17d46b4955546fa862c61b61bcc035/mycobot_description/urdf/mycobot_280_jn)
- Browser assets include Three.js 0.180.0 (MIT) and Geologica from Fontsource 5.3.0 (SIL OFL 1.1). Their license texts are in [studio/vendor](kobot/studio/vendor).

### CAD assets

The [browser GLB](kobot/studio/models/mycobot-280-jn.glb) tessellates the vendor's eight COLLADA links into lighter geometry and keeps the six movable joint frames. The upstream license is included in [models/LICENSE](kobot/studio/models/LICENSE). The studio applies its own materials to the assembly.

To rebuild the GLB, download the pinned vendor assembly directory linked above. In a separate Python 3.12 environment, install the offline conversion tools and run the importer with the downloaded directory.

```sh
python3 -m pip install trimesh==5.2.2 pycollada==0.9.3 fast-simplification==0.2.0 scipy
python3 tools/import_mycobot_cad.py /path/to/mycobot_280_jn kobot/studio/models/mycobot-280-jn.glb
```
