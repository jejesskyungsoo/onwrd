import { mkdir, readFile, writeFile } from "node:fs/promises";
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import EmbeddedPostgres from "embedded-postgres";
import { provision } from "./provision-local.mjs";

const path = (name) => fileURLToPath(new URL("../.local/" + name, import.meta.url));
const infoPath = path("postgres.json");
await mkdir(path(""), { recursive: true });
let info;
try {
  info = JSON.parse(await readFile(infoPath, "utf8"));
} catch (error) {
  if (error.code !== "ENOENT") throw error;
  info = {
    port: Number(process.env.ONWRD_PG_PORT || "55432"),
    password: randomBytes(24).toString("hex"),
  };
  await writeFile(infoPath, JSON.stringify(info), { flag: "wx", mode: 0o600 });
}
const pg = new EmbeddedPostgres({
  databaseDir: path("postgres"),
  user: "onwrd",
  password: info.password,
  port: info.port,
  persistent: true,
  initdbFlags: ["--encoding=UTF8", "--locale=C"],
  postgresFlags: ["-h", "127.0.0.1"],
  onLog: () => {},
  onError: (message) => console.error(message),
});
try {
  await readFile(path("postgres/PG_VERSION"));
} catch (error) {
  if (error.code !== "ENOENT") throw error;
  await pg.initialise();
}
await pg.start();
await provision(info);
console.info("PostgreSQL ONWRD aktif pada 127.0.0.1:" + info.port);
let stopping = false;
async function stop() {
  if (stopping) return;
  stopping = true;
  await pg.stop();
  process.exit(0);
}
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
if (process.argv[2]) {
  const stopSignal = process.argv[2];
  const check = setInterval(async () => {
    try { await readFile(stopSignal); }
    catch (error) { if (error.code === "ENOENT") return; throw error; }
    clearInterval(check);
    await stop();
  }, 300);
}
