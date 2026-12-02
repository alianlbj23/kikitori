import { launch, CLICK, START_STATE, sleep, waitFor } from "./lib.mjs";

const app = await launch({ tag: "smoke", port: 9400 });
try {
  await app.ready();
  await app.page.eval(`document.querySelectorAll('dialog[open]').forEach((d) => d.close())`);
  await app.shot("idle");
  await app.page.eval(CLICK("#start"));
  await waitFor("running", async () => (await app.page.eval(START_STATE)) === "running", 90_000);
  await sleep(8000);
  console.log("lines", await app.page.eval(`document.querySelectorAll('#transcript > li').length`));
  await app.shot("running");
  console.log("console:", app.page.console.slice(-5));
} finally {
  await app.close();
}
