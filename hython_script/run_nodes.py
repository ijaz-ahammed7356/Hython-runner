"""
This script is intended to be executed by Hython (Houdini's Python) and run inside the Houdini process.
Usage from command line: hython run_nodes.py <path_to_hip> <stages_csv>

It expects /out nodes named "preprocess", "process", and "postprocess".
"""
import sys
import os

def main(argv):
    hip = argv[1] if len(argv) > 1 else None
    stages = argv[2].split(',') if len(argv) > 2 and argv[2] else []
    usd_path = argv[3] if len(argv) > 3 and argv[3] else None

    # Try to import hou. When running outside Hython, do a dry-run print.
    try:
        import hou
    except Exception:
        print("[run_nodes] hou module not available; running in dry-run mode.")
        print(f"Would open hip: {hip}")
        print(f"Would run stages: {stages}")
        return 0

    if hip:
        print(f"Opening hip: {hip}")
        hou.hipFile.load(hip)

    # If an USD path was provided, try to find a USD Import node under /obj/ANIM
    if usd_path:
        try:
            anim = hou.node('/obj/ANIM')
            if anim is None:
                print("/obj/ANIM not found; skipping USD import update.")
            else:
                # Look for the specific USD import node named 'usdimport1'
                usd_node = anim.node('usdimport1')
                if usd_node is None:
                    print("Node 'usdimport1' not found under /obj/ANIM; skipping USD import update.")
                else:
                    # Set the specific parameter 'filepath1'
                    filepath_parm = usd_node.parm('filepath1')
                    if filepath_parm is None:
                        print(f"Parameter 'filepath1' not found on {usd_node.path()}; skipping USD import update.")
                    else:
                        try:
                            filepath_parm.set(usd_path)
                            print(f"Set USD path on {usd_node.path()}.filepath1 -> {usd_path}")

                            # Try to extract frame range from the USD cache and set Houdini's frame range
                            start_frame = None
                            end_frame = None
                            try:
                                from pxr import Usd, Sdf
                                stage = Usd.Stage.Open(usd_path)
                                start_frame = None
                                end_frame = None
                                # Prefer root layer metadata if present
                                try:
                                    root = stage.GetRootLayer()
                                    if root is not None:
                                        st = getattr(root, 'startTimeCode', None)
                                        en = getattr(root, 'endTimeCode', None)
                                        if st is not None:
                                            start_frame = float(st)
                                        if en is not None:
                                            end_frame = float(en)
                                except Exception:
                                    pass

                                # If metadata not useful, inspect time samples across attributes
                                if start_frame is None or end_frame is None or (start_frame == end_frame):
                                    min_t = None
                                    max_t = None
                                    for prim in stage.Traverse():
                                        for attr in prim.GetAttributes():
                                            try:
                                                times = attr.GetTimeSamples()
                                            except Exception:
                                                continue
                                            for t in times:
                                                try:
                                                    tf = float(t)
                                                except Exception:
                                                    continue
                                                if min_t is None or tf < min_t:
                                                    min_t = tf
                                                if max_t is None or tf > max_t:
                                                    max_t = tf
                                    if min_t is not None and max_t is not None:
                                        start_frame = min_t
                                        end_frame = max_t

                                if start_frame is not None and end_frame is not None:
                                    print(f"Extracted frame range from USD via pxr: {start_frame} - {end_frame}")
                                else:
                                    print("pxr available but no frame range found in USD metadata or time samples.")
                            except Exception:
                                # Fallback: attempt to parse ASCII USD for startTimeCode/endTimeCode
                                try:
                                    import re
                                    with open(usd_path, 'r', encoding='utf-8', errors='ignore') as f:
                                        txt = f.read(200000)
                                        m1 = re.search(r'startTimeCode\s*=\s*([-+]?\d+\.?\d*)', txt)
                                        m2 = re.search(r'endTimeCode\s*=\s*([-+]?\d+\.?\d*)', txt)
                                        if m1:
                                            start_frame = float(m1.group(1))
                                        if m2:
                                            end_frame = float(m2.group(1))
                                        if start_frame is not None or end_frame is not None:
                                            print(f"Extracted frame range from USD ASCII: {start_frame} - {end_frame}")
                                except Exception as e2:
                                    print(f"Could not extract frame range from USD: {e2}")

                            # If we have both frames, set the Houdini playbar ranges
                            try:
                                if start_frame is not None and end_frame is not None:
                                    s = int(round(float(start_frame)))-20 # Subtract 20 frames for pre-roll
                                    e = int(round(float(end_frame)))+5 # Add 5 frames for post-roll
                                    try:
                                        hou.playbar.setFrameRange(s, e)
                                    except Exception:
                                        pass
                                    try:
                                        hou.playbar.setPlaybackRange(s, e)
                                    except Exception:
                                        pass
                                    try:
                                        hou.setFrame(s)
                                    except Exception:
                                        pass
                                    print(f"Set Houdini frame range to {s}-{e}")

                            except Exception as e:
                                print(f"Error setting Houdini frame range: {e}")

                            # Save the HIP file after updating the USD path and frame range
                            hou.hipFile.save()
                            print(f"Saved HIP file with updated USD path and frame range: {hip}")
                        except Exception as e:
                            print(f"Failed to set filepath1 on {usd_node.path()}: {e}")
        except Exception as e:
            print(f"Error while updating USD import: {e}")

    out = hou.node('/out')
    if out is None:
        print("/out context not present in hip file.")
        return 1

    node_map = {n.name(): n for n in out.children()}

    for stage in ['preprocess', 'process', 'postprocess']:
        if stage in stages:
            node = node_map.get(stage)
            if not node:
                print(f"Stage node '{stage}' not found under /out.")
                continue
            # determine frame range/frames for this stage
            try:
                # prefer playbackRange if available
                try:
                    pr = hou.playbar.playbackRange()
                    startf, endf = pr
                except Exception:
                    try:
                        fr = hou.playbar.frameRange()
                        startf, endf = fr
                    except Exception:
                        startf = hou.frame()
                        endf = startf
                frames = int(round(endf - startf + 1))
            except Exception:
                frames = 1

            # Emit info token containing frame count
            print(f"STAGE_INFO: {stage} frames={frames}")

            # Emit explicit start token so external tools can track progress
            print(f"STAGE_START: {stage}")
            print(f"Running {stage} ({node.path()})")
            try:
                # cook the node and wait
                import time
                t0 = time.time()
                node.render()
                t1 = time.time()
                duration = t1 - t0
            except Exception as e:
                print(f"Error running {stage}: {e}")
                # Emit done token with error and approximate duration
                try:
                    import time
                    t1 = time.time()
                    duration = t1 - t0
                except Exception:
                    duration = 0.0
                print(f"STAGE_DONE: {stage} error duration={duration:.3f} frames={frames}")
                return 2
            # Emit explicit done token with duration and frames
            print(f"STAGE_DONE: {stage} ok duration={duration:.3f} frames={frames}")

    return 0


if __name__ == '__main__':
    rc = main(sys.argv)
    sys.exit(rc)
