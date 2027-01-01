# Physical audit: the EV3 rover in real bricks

The 74-part EV3 rover (`EV3_DriveBase` + `EV3_ArmLift` + `EV3_ColorSensorMount`) was built from a MINDSTORMS EV3 set (31313-1) on 1 January 2027, following the 3D viewer on the [project page](https://rupam-tinkers.github.io/lego-robotics-ai/?set=ev3). Photos of the steps and the finished robot are in [the story](https://rupam-tinkers.github.io/lego-robotics-ai/story.html#ev3-build).

**Result: it was built as designed, and the build went well.** All parts fit, the robot is solid and stable, and its cables are connected. **It has not run a program yet**, so driving and lifting are not tested.

## What the builder reported

- The instructions were quite easy to follow, except for the last 3 steps. Skipping ahead shows how the color sensor fits to the body.
- The build looks solid and stable. While adding pins and arranging cables, though, pieces often came loose.
- There were no problems connecting the cables, and all ports are reasonably free. The exception is the arm at the back, where all motor cables go. It was tricky to make sure that no cable affects the arm's movement.
- No color differences stood out.
- It is a good start, but not ready for a competition. Competition designs need a rigid base that can be reused for most missions, and special arms that can be swapped fast.

## Findings

| # | Finding | Severity | Proposed fix |
|---|---|---|---|
| 1 | The last three steps (13 to 15) are unclear. The color sensor comes first, then an axle, and only then the two cross blocks that hold it on the robot. | Medium | Start from the robot: cross blocks, then axle, then sensor |
| 2 | **Nothing plans or checks the cables.** The motor ports are at the back of the brick, next to the moving arm. | Medium | Let the builder find the route, record it (see below) and use it in the next design |
| 3 | Pieces often come loose while someone works on the robot. Which joints is not recorded yet. | Medium | Note which parts come off, then add pins or bracing there |
| 4 | There is no quick way to swap the arm. | For a later release | A rigid, reusable base with quick-change attachments |

These findings need no change to the SHACL rules yet. The parts, ports and plugs were right. Finding 2 may need a way to describe cable routes first.

## How the cables were run

Left and right are as seen from behind the robot. The photos show the ports in use and the route. The builder confirmed that the arm motor is on A. Which driving motor is on B and which on C comes from the generated starter program and is not confirmed yet.

| Device | Port | Route |
|---|---|---|
| Arm motor (medium) | A | Its socket faces right, away from the arm |
| Left driving motor (large) | B | From the socket at the front, along the right side between brick and motors, behind the red beam, to the back |
| Right driving motor (large) | C | The same |
| Color sensor | 1 | Short way up to the front of the brick |

The spare cable is looped at the front, above the color sensor. Photos: [back][p19], [right side][p18], [front][p20].

**What later designs should keep:**

- The ports of the brick and the sockets of the motors stay free.
- Cables and the arm are on different sides: the arm on the left, the cables on the right.
- No cable enters the space the arm moves through.

For now these are notes for people and agents. No check reads them. How to state cable constraints so that designs keep to them is still open.

## Not tested

- Driving, turning and the starter program. Before the first run, compare the ports with the table above.
- The arm under its own power, and how much it can lift.
- Strength of the joints. "Solid and stable" is what the builder saw and felt, not a measurement.

[p18]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_EV3/18_cables_right_side.webp
[p19]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_EV3/19_cables_motor_ports_at_the_back.webp
[p20]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_EV3/20_cables_sensor_port_at_the_front.webp
