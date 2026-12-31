import { statSync } from "node:fs";
import { resolve } from "node:path";
import { loadAllTestCases, type FullConfig } from "@nekosu/maa-tools";
import build from "./android/build-config.json";

const casesCwd = resolve(import.meta.dirname, "tests/recognition");

export default {
    cwd: import.meta.dirname,
    interfacePath: "assets/interface.json",
    // The shared Python/Android pin uses PEP 440; maa-node publishes SemVer.
    maaVersion: build.maafw.replace(/rc(\d+)$/, "-rc.$1"),
    maaCache: resolve(import.meta.dirname, "node_modules/.cache/maa-tools"),
    maaLogDir: "debug/maa-tools",
    check: {},
    test: {
        casesCwd,
        agent: false,
        job: 1,
        errorDetailsPath: "debug/maa-tools/failures.json",
        async cases() {
            const [groups, invalid] = await loadAllTestCases(casesCwd, "*.json");
            if (invalid.length) throw new Error(`无效识别用例：${invalid.join(", ")}`);
            // maa-tools can report success when only some of the images were skipped.
            for (const { configs, cases } of groups) {
                for (const { image } of cases) {
                    const file = resolve(casesCwd, configs.imageRoot ?? "", image);
                    if (!statSync(file).isFile()) throw new Error(`不是图片文件：${file}`);
                }
            }
            return groups;
        },
    },
} satisfies FullConfig;
