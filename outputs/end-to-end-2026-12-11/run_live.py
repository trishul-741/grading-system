"""Keep live-provider evidence separate while Docker checks run concurrently."""
import shutil
import run_e2e as runner

live_state = runner.OUT / "live-evidence.json"
if not live_state.exists():
    shutil.copyfile(runner.STATE, live_state)
runner.STATE = live_state
runner.main()
