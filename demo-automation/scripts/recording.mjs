// The final continuous recording, including the live V2 and V3 deployments. Run: npm run demo
// Add --manual-transitions to run docker-demo.ps1 v2/v3 yourself when prompted in the log.
import { runTake } from './take.mjs';
import { log } from './config.mjs';

try {
  const report = await runTake('record');
  log(`Final MP4: ${report.mp4}`);
  log('Next: npm run demo:verify');
  process.exit(0);
} catch (err) {
  log(`Recording failed: ${err.message}`);
  log('Any partial take is preserved under output/failed/. Restore the baseline before retrying (see DEMO_RUNBOOK.md).');
  process.exit(1);
}
