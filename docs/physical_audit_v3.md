# Physical audit: the v3 rover in real bricks

The 90-part rover [`competition_rover_v3.ldr`](https://github.com/rupam-tinkers/lego-kg-mcp/blob/main/examples/closed_loop_demo/competition_rover_v3.ldr) was built from a SPIKE Prime set (45678-1) on 29 December 2026, following the 3D viewer on the [project page](https://rupam-tinkers.github.io/lego-robotics-ai/#real-build).

**Result: it works.** It drives and the lift moves up and down. Two things need to improve: the building instructions, and the lift, which is not ready for practical tasks yet.

## What the builder reported

- The robot works and is a good first design. It is not a competition winner, but the agent was never told what to build for.
- Some steps in the 3D view are not clear enough. A second builder could not tell which way some parts face or how sections come together.
- The connectors had to be guessed in places.
- A few pieces are a different color from the model.
- The lift does not wobble while it moves. If its motor turns further than the lift has room for, it breaks the structure apart. The lift frame is not ready for practical tasks.
- The robot did not feel close to tipping. The lift is at the back, above the single castor ball, so anything added there without keeping the weight centered could tip the robot to the left or right.
- The cables were not a problem. The ports are easy to reach in this design.
- The wheels are the standard SPIKE Prime ones, and there are no concerns about their grip for now.

## Findings

Findings 1 to 3, 6 and 7 come from the builder. Findings 4 and 5 come from comparing the photos with the 3D model afterwards. The builder has confirmed both. Finding 4 is fixed on the robot, so the frame is now level with the backs of the drive motors, as in the model. The hub is still turned around (finding 5). Neither of these two stopped the robot from working. The photos and video show the rover as first built, before the fix.

| # | Finding | Severity | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | The direction of parts is unclear in some steps. In step 6 the frame went on the underside first and was then moved to the top. | Medium | Photos [03][p03], [04][p04] | Viewer: highlight the new parts and turn the camera to the side they go on |
| 2 | It is unclear which connector to use and where. | Medium | Builder's report | Viewer: list the parts of each step, with pins and axles by color and length |
| 3 | Some colors differ: for example, red sensor arms where the model has magenta. | Cosmetic | Photos [07][p07], [09][p09] | None needed. Color has no effect on the checks |
| 4 | **Missed during the build, fixed since.** The frame and hub sat about 2 studs further back than in the model. The two black pins in the backs of the motors were inside the frame opening, not in its rear bar. In photo 13 the real frame shows three holes between the lift and the wheel, and the model shows two. The builder saw no effect on balance or function, so it was left as it was for the first iteration. | Low | Photos [04][p04], [13][p13] | Split step 6 in the `DriveBase_2Wheel` builder, or show the holes to line up |
| 5 | The hub is turned around. On the real robot its center button is at the sensor end, and in the model it is at the lift end. Confirmed by the builder. | Low for the build, medium for code that uses the gyro | Photo [05][p05] | Mark the hub's direction in step 7. Ask for it when generating starter code |
| 6 | **The lift motor can break the lift.** Nothing stops the motor at the end of the travel, so it keeps pushing and the structure comes apart. In the model the carriage has 80 LDU (32 mm) of travel, which is only about 305° of motor rotation: about 150° each way from the middle. | High | Builder's report; travel from the `RackPinionLift` builder | Until the lift is redesigned, start halfway up, turn the motor no more than about 120° either way, and stop when it stalls. Then redesign the lift frame |
| 7 | **Loads on the lift can tip the robot sideways.** The robot stands on three points, two wheels and one castor ball, and the lift's carriage is behind the castor. | Medium once the lift carries something | Builder's report; estimate below | Check stability with a load on the lift. Consider a wider support at the back |

The viewer changes proposed for findings 1, 2 and 5 are live since [lego-robotics-ai PR 5](https://github.com/rupam-tinkers/lego-robotics-ai/pull/5).

Findings 1 to 5 need no new SHACL rule: the parts, ports and pins were right, and what went wrong was how the steps were shown. Findings 6 and 7 are gaps in the checks. The assembler tests the robot standing still and without a load.

## What the build confirmed

- **The lift works within its travel**, without wobbling. SimStudio could not show this, because it has no rack-and-pinion. See finding 6 for its limit.
- **Real cables fit** and are easy to manage. All four reach the hub and are looped over the top of it (photo [08][p08]).
- **Four ports are enough.** In the [video][video], the SPIKE app program runs the lift on port A and drives with B and C. The photos show A to D in use, so the color sensor should be on D.

## How much can the lift carry before the robot tips?

This is an estimate from the 3D model (426 g, standing still on a flat floor), not a test on the real robot. It covers tipping only, not whether the lift can hold the weight.

| Where the load sits, on the outer face of the lift carriage | Load that tips the robot |
|---|---|
| Centered | about 540 g |
| 1 stud to one side | about 400 g |
| 5 studs to one side | about 190 g |
| 10 studs to one side | about 115 g |

Driving, turning and bumps lower these numbers.

## Not measured

The notes above are what the builder saw and felt. Nothing was measured with a tool: not the tipping angle, the grip of the wheels, the stiffness of the cables, or the load the lift and its two mounting pins can take. The gravity check gave 63.5 LDU (25 mm) of margin for the model. It was not run for the first build, where the hub sat further back (finding 4).

[p03]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/03_step06_frame_first_fitted_on_underside.webp
[p04]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/04_step06_frame_refitted_on_top.webp
[p05]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/05_step07_hub_mounted_top_view.webp
[p07]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/07_step12_color_sensor_attached_underside.webp
[p08]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/08_finished_rover_top_view_with_cables.webp
[p09]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/09_finished_rover_right_side.webp
[p13]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/13_real_vs_model_right_side.webp
[video]: https://rupam-tinkers.github.io/lego-robotics-ai/assets/stage3/real_build_result_spike_Prime/WorkingModel01.mp4
