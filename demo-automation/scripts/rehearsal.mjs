// Full dry run: complete V1-V2-V3 lifecycle in a disposable lab session, recorded by OBS to
// output/final-v6/dry-run/ with internal QA screenshots. Run: npm run demo:rehearse
import { runTake } from './take.mjs';
import { log } from './config.mjs';

try {
  await runTake('dryrun');
  log('Rehearsal complete. If it looked right: npm run demo');
  process.exit(0);
} catch (err) {
  log(`Rehearsal failed: ${err.message}`);
  process.exit(1);
}
