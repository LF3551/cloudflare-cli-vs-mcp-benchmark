import { bindings, defineConfig, triggers } from "cf/config";

export default defineConfig({
	worker: {
		name: "edge-router",
		compatibilityDate: "2026-12-01",
		entrypoint: "src/index.ts",
		triggers: [
			triggers.scheduled({
				schedule: "*/15 * * * *",
			}),
		],
		env: {
			APP_DB: bindings.d1({
				name: "prod-db",
				id: "00000000-0000-0000-0000-000000000001",
			}),
			SESSION_KV: bindings.kv({
				id: "abcd1234abcd1234abcd1234abcd1234",
			}),
			ASSETS_BUCKET: bindings.r2({
				name: "prod-assets",
			}),
		},
	},
});
