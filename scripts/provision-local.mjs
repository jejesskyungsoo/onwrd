import { readFile, writeFile } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import EmbeddedPostgres from "embedded-postgres";

const path = (name) => fileURLToPath(new URL("../.local/" + name, import.meta.url));

export async function provision(info) {
  const instance = new EmbeddedPostgres({ user: "onwrd", port: info.port, password: info.password });
  const client = instance.getPgClient("postgres", "127.0.0.1");
  await client.connect();
  const main = "onwrd_app";
  const demo = "onwrd_demo_app";
  try {
    await client.query("SELECT pg_advisory_lock(78202330)");
    for (const name of [main, demo]) {
      const existing = await client.query("SELECT 1 FROM pg_database WHERE datname = $1", [name]);
      if (!existing.rowCount) {
        // Identifiers come from the fixed list above.
        await client.query("CREATE DATABASE " + name + " TEMPLATE template0 ENCODING 'UTF8' LC_COLLATE 'C' LC_CTYPE 'C'");
      }
    }
  } finally {
    await client.end();
  }
  const url = (db) => "postgresql+pg8000://onwrd:" + info.password + "@127.0.0.1:" + info.port + "/" + db;
  await writeFile(path("postgres-ready.json"), JSON.stringify({
    databaseUrl: url(main), demoDatabaseUrl: url(demo),
  }), { mode: 0o600 });
}

if (import.meta.url === pathToFileURL(process.argv[1] || "").href) {
  await provision(JSON.parse(await readFile(path("postgres.json"), "utf8")));
}
