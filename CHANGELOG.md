# Changelog

## [0.5.0](https://github.com/dimbrici/black-museum/compare/v0.4.0...v0.5.0) (2026-12-31)


### ⚠ BREAKING CHANGES

* **tools:** rename the package tools and split orch-dispatch.ts ([#164](https://github.com/dimbrici/black-museum/issues/164))

### Features

* **bm:** use the checks from a terminal, without the orchestrator ([#151](https://github.com/dimbrici/black-museum/issues/151)) ([826f976](https://github.com/dimbrici/black-museum/commit/826f9767a7fc3de6f1e8daa21541c210c4708890))
* **evals:** keep the design judge questions in the project ([#150](https://github.com/dimbrici/black-museum/issues/150)) ([7eea9be](https://github.com/dimbrici/black-museum/commit/7eea9bee9701b053e27575099d5a8a4c43037296))
* **orch-wait:** let code check the workers during a long wait ([#144](https://github.com/dimbrici/black-museum/issues/144)) ([f9167a1](https://github.com/dimbrici/black-museum/commit/f9167a148a297022353d7f40f88b6a844e25e96d))
* **orchestrator:** register the Orchestrator's tools only in its own session ([#159](https://github.com/dimbrici/black-museum/issues/159)) ([8d5521b](https://github.com/dimbrici/black-museum/commit/8d5521bf1f12cab757a341ae3fa378caa50c026b))
* **orchestrator:** use a backup model when the reviewer's is refused ([#152](https://github.com/dimbrici/black-museum/issues/152)) ([9c4642d](https://github.com/dimbrici/black-museum/commit/9c4642d52a0c6a9cbc0c8a595a00d4344fa69b43))
* **review:** check every change against the project's rules ([#161](https://github.com/dimbrici/black-museum/issues/161)) ([c201199](https://github.com/dimbrici/black-museum/commit/c201199c1b6ef0ed7a9163bcd2aee76226d13df8))
* **review:** keep what the contract did about each proven bug ([#171](https://github.com/dimbrici/black-museum/issues/171)) ([0c1e84b](https://github.com/dimbrici/black-museum/commit/0c1e84bea10b3a69bbe6c285c334502a80ad8f57))


### Bug Fixes

* **bm:** give a terminal client next steps it can follow ([#173](https://github.com/dimbrici/black-museum/issues/173)) ([494445a](https://github.com/dimbrici/black-museum/commit/494445adbd564d8288249f259d442d27bcdf6366))
* **bm:** pin pi-meter v0.5.1 ([#155](https://github.com/dimbrici/black-museum/issues/155)) ([598a53c](https://github.com/dimbrici/black-museum/commit/598a53c189eb3aecda1e536ccd70d3811e569714))
* **bm:** pin pi-meter v0.5.2 ([#156](https://github.com/dimbrici/black-museum/issues/156)) ([0f9f8dc](https://github.com/dimbrici/black-museum/commit/0f9f8dcc77bc0b3dcbffc6221eddfb497d56fdd8))
* **bm:** say what is really in the folder after a failed merge ([#174](https://github.com/dimbrici/black-museum/issues/174)) ([a6b2562](https://github.com/dimbrici/black-museum/commit/a6b2562b2aa46ce1a44ae8bb13dc00591220be7e))
* **checks:** count support files of a test folder as tests ([#140](https://github.com/dimbrici/black-museum/issues/140)) ([e46e80b](https://github.com/dimbrici/black-museum/commit/e46e80bba806469ccb2ab5bf90e0bf585866131a))
* **evals:** keep the workers' session transcripts with the trial ([#158](https://github.com/dimbrici/black-museum/issues/158)) ([79ac814](https://github.com/dimbrici/black-museum/commit/79ac814e760539dd590fdfd2e6498d921c6a4272))
* **orch-open:** accept slash-less folders and try regression tests early ([#160](https://github.com/dimbrici/black-museum/issues/160)) ([ac09bfb](https://github.com/dimbrici/black-museum/commit/ac09bfb0440f9eb233761735bfef5595b1d0c646))
* **orch-open:** treat test commands named as golden as checks ([#139](https://github.com/dimbrici/black-museum/issues/139)) ([ac434d3](https://github.com/dimbrici/black-museum/commit/ac434d318cf36c85a8d55555d77a6044be8f067b))
* **orch-run:** ask again when code changes after the approval ([#147](https://github.com/dimbrici/black-museum/issues/147)) ([b23a511](https://github.com/dimbrici/black-museum/commit/b23a51123fdac89a71b4b813d771dc066c92585b))
* **orch-run:** finish a failed merge when the worker is gone ([#145](https://github.com/dimbrici/black-museum/issues/145)) ([d033beb](https://github.com/dimbrici/black-museum/commit/d033bebc2d12e8c4a638b7742019c3b05d1a2064))
* **orch:** count the fix cycles of replaced packages ([#163](https://github.com/dimbrici/black-museum/issues/163)) ([6a50fae](https://github.com/dimbrici/black-museum/commit/6a50fae32c5226a157130243bfca0dea7d8d3386))
* **record-review:** a replacement still has to pass the tests that failed before ([#146](https://github.com/dimbrici/black-museum/issues/146)) ([51b4bbd](https://github.com/dimbrici/black-museum/commit/51b4bbd54fcb85d45b0e205404d0d89922241b6b))
* **relay:** file events in the inbox the Orchestrator reads ([#143](https://github.com/dimbrici/black-museum/issues/143)) ([63c8402](https://github.com/dimbrici/black-museum/commit/63c840267c9e34fbb338316f2ea27e52d06fecae))
* **review:** stop a review case from running itself without end ([#165](https://github.com/dimbrici/black-museum/issues/165)) ([3a330a7](https://github.com/dimbrici/black-museum/commit/3a330a783a6a113a711e56227c2a1a207e9e8224))
* **run-command:** hand in only after the worker's own command ended ([#142](https://github.com/dimbrici/black-museum/issues/142)) ([18dc49a](https://github.com/dimbrici/black-museum/commit/18dc49a8c9f32064f5dcdf87d331f65d6445e9e1))
* **run-package:** a "yes" sent after the code changed no longer merges it ([#166](https://github.com/dimbrici/black-museum/issues/166)) ([a7c6396](https://github.com/dimbrici/black-museum/commit/a7c63964cdbe91d2344e626c95716633b046474f))


### Code Refactoring

* **tools:** rename the package tools and split orch-dispatch.ts ([#164](https://github.com/dimbrici/black-museum/issues/164)) ([e734fb7](https://github.com/dimbrici/black-museum/commit/e734fb7c42495e5ce5b965f48415c09544f23a18))

## [0.4.0](https://github.com/dimbrici/black-museum/compare/v0.3.0...v0.4.0) (2026-12-25)


### Features

* **bm:** install pi-meter as an optional pi package ([#72](https://github.com/dimbrici/black-museum/issues/72)) ([9577e1a](https://github.com/dimbrici/black-museum/commit/9577e1aa7a87c1697b7ca6ba11002ac0071db809))
* **bm:** installing the CLI sets the machine up, and init only links a repo ([#94](https://github.com/dimbrici/black-museum/issues/94)) ([f264f0b](https://github.com/dimbrici/black-museum/commit/f264f0b56d485320fcf3098df0d89115254e7fab))
* **bm:** pin pi-meter to v0.2.0 ([#80](https://github.com/dimbrici/black-museum/issues/80)) ([891eb6c](https://github.com/dimbrici/black-museum/commit/891eb6ca37dbd2d05da795c0cf122c2e0301464a))
* **checks:** choose which checks run on a finished change in one file ([#109](https://github.com/dimbrici/black-museum/issues/109)) ([e34acf1](https://github.com/dimbrici/black-museum/commit/e34acf1d8193b01a0bae73b7ba3057c0618d5f75))
* **checks:** run your own checks and let a finding raise the route ([#110](https://github.com/dimbrici/black-museum/issues/110)) ([7685daa](https://github.com/dimbrici/black-museum/commit/7685daa7cc1972a0a3b68e1e99017b5bbeb4d0c5))
* **deliver-task:** build worker briefs from the package file ([#71](https://github.com/dimbrici/black-museum/issues/71)) ([63b98cb](https://github.com/dimbrici/black-museum/commit/63b98cb2c843b30836f2bf41591191ff91e23291))
* **explore-feature:** plain steps, a gate in code and fresh readers for complex features ([#81](https://github.com/dimbrici/black-museum/issues/81)) ([1a2704c](https://github.com/dimbrici/black-museum/commit/1a2704cba0cd4be7303a4dfe524271f3b64bdf17))
* **framework:** check the pi extensions as the fifth, outermost ring ([#66](https://github.com/dimbrici/black-museum/issues/66)) ([828a9f3](https://github.com/dimbrici/black-museum/commit/828a9f3c1aaa2590290a6c0445ae2aa82a1ab3e2))
* **framework:** enforce delivery rules in code and add a light path ([#69](https://github.com/dimbrici/black-museum/issues/69)) ([ec05f91](https://github.com/dimbrici/black-museum/commit/ec05f91e8a98064fd1362b5ca032a37c77e77251))
* **framework:** turn the fix cap, test, family and review rules into checks ([#70](https://github.com/dimbrici/black-museum/issues/70)) ([bcb83ad](https://github.com/dimbrici/black-museum/commit/bcb83ad1ea75d5d04f2337e7d389e0650da8c6ad))
* **helpers:** check a high-risk plan before implementation ([#74](https://github.com/dimbrici/black-museum/issues/74)) ([fe855f0](https://github.com/dimbrici/black-museum/commit/fe855f0485968bdbc2c7032ab296d46b99a62612))
* **helpers:** choose a low, medium or high risk route per package ([#73](https://github.com/dimbrici/black-museum/issues/73)) ([a2e6ae4](https://github.com/dimbrici/black-museum/commit/a2e6ae4dde92604f482db9ffa726f532c54d4900))
* **orch-dispatch:** finish a package in one call ([#103](https://github.com/dimbrici/black-museum/issues/103)) ([41fa98d](https://github.com/dimbrici/black-museum/commit/41fa98d7d67e48c2a737670789bf2842839c2047))
* **orch-open:** name the test command once per repository, and keep earlier answers in a fix report ([#116](https://github.com/dimbrici/black-museum/issues/116)) ([d9e8e49](https://github.com/dimbrici/black-museum/commit/d9e8e49926fe0c820c62f6940f7cf10035dac2a6))
* **orch-open:** run the test commands that belong to what a package may change ([#121](https://github.com/dimbrici/black-museum/issues/121)) ([4bab5db](https://github.com/dimbrici/black-museum/commit/4bab5db2a55b8d1cb5ed7264ddcff57aeb427cfa))
* **orch-open:** set the risk from yes/no questions, low only for simple tasks ([#133](https://github.com/dimbrici/black-museum/issues/133)) ([79c1135](https://github.com/dimbrici/black-museum/commit/79c11359be1ad7715bf2f6ea887df8dbb651d009))
* **orchestrator:** one path for all work, with code writing the record ([#111](https://github.com/dimbrici/black-museum/issues/111)) ([c37a8b7](https://github.com/dimbrici/black-museum/commit/c37a8b786170a34863cb0b9d2aed566bc6616889))
* **orchestrator:** show worker and reviewer the human's own words ([#112](https://github.com/dimbrici/black-museum/issues/112)) ([b5c517e](https://github.com/dimbrici/black-museum/commit/b5c517e4a65f5caed950e87608f111d15066d699))
* **orch:** let the orchestrator do low-risk work itself, and refuse it elsewhere ([#84](https://github.com/dimbrici/black-museum/issues/84)) ([aa67bcf](https://github.com/dimbrici/black-museum/commit/aa67bcfbf306c30bc030e94007eaeec321ac41b5))
* **orch:** name each worker's pi session after the worker ([#78](https://github.com/dimbrici/black-museum/issues/78)) ([96bb80c](https://github.com/dimbrici/black-museum/commit/96bb80c9dacbd72b75d1bc9cd85f528774865051))
* **orch:** replace worker text markers with the orch_report tool ([#102](https://github.com/dimbrici/black-museum/issues/102)) ([36ff74b](https://github.com/dimbrici/black-museum/commit/36ff74b90e501da5051fb769e0931e5b4c06c502))
* **orch:** run a package with one tool that reads its record ([#105](https://github.com/dimbrici/black-museum/issues/105)) ([98275a7](https://github.com/dimbrici/black-museum/commit/98275a7bf3da302167870d11861b8173ee156414))
* **orch:** wait for the next worker event instead of sleeping ([#104](https://github.com/dimbrici/black-museum/issues/104)) ([a471dc6](https://github.com/dimbrici/black-museum/commit/a471dc6f241722c0c58c20359022ff29f3f16371))
* **review:** have the reviewer write its own cases, and run them in code ([#113](https://github.com/dimbrici/black-museum/issues/113)) ([4b3a7a4](https://github.com/dimbrici/black-museum/commit/4b3a7a40ba461021ff408644c2d24dff4583b6b1))
* **routing:** correctness floor on the fast track, shape metrics recorded ([#95](https://github.com/dimbrici/black-museum/issues/95)) ([c891631](https://github.com/dimbrici/black-museum/commit/c891631828f0c6fea35f0be053c7e22b7d831db0))
* **routing:** gate Low work with CRAP and duplication checks instead of model size ([#92](https://github.com/dimbrici/black-museum/issues/92)) ([39f8f7b](https://github.com/dimbrici/black-museum/commit/39f8f7ba06ee17535e66f28fb86653074dd0eb0d))
* **skills:** add a drift check between specs and code ([#79](https://github.com/dimbrici/black-museum/issues/79)) ([9a32982](https://github.com/dimbrici/black-museum/commit/9a32982d6e94123230dcc807fe14117f26b2b091))
* **write-pr:** refresh authoring guidance and script publishing ([#96](https://github.com/dimbrici/black-museum/issues/96)) ([57a6eb4](https://github.com/dimbrici/black-museum/commit/57a6eb4599aee497aee87492c9259de092845809))


### Bug Fixes

* **bm:** keep skill test folders out of the package and payload ([#98](https://github.com/dimbrici/black-museum/issues/98)) ([3147c5b](https://github.com/dimbrici/black-museum/commit/3147c5bc38b60c2ed95bff3b3e74b3cc2f09e166))
* **bm:** remove files that a newer version no longer ships ([#114](https://github.com/dimbrici/black-museum/issues/114)) ([23cbba9](https://github.com/dimbrici/black-museum/commit/23cbba93d2ec633929361f2e6f84452c575c3eae))
* **dispatch:** send the events of a worker in its own folder to the orchestrator ([#120](https://github.com/dimbrici/black-museum/issues/120)) ([a3e224c](https://github.com/dimbrici/black-museum/commit/a3e224c60903b5ae8dd8d6fa9b46db0b54ddb156))
* **evals:** do not count the harness's own files against the answer ([#131](https://github.com/dimbrici/black-museum/issues/131)) ([a8585be](https://github.com/dimbrici/black-museum/commit/a8585be8804b6b7a34b2da653e278b466478f915))
* **evals:** track the eval-bm image definition and its build steps ([#107](https://github.com/dimbrici/black-museum/issues/107)) ([c02bfa7](https://github.com/dimbrici/black-museum/commit/c02bfa753e961860f0bb7fc5cbf4952dad861dbf))
* **guard:** recognise an orchestrator that only herdr names, and refuse pi ([#119](https://github.com/dimbrici/black-museum/issues/119)) ([9ee642f](https://github.com/dimbrici/black-museum/commit/9ee642f11259256f93287ca7713c07774e679c21))
* **handoff:** run a worker's checks when it hands in ([#136](https://github.com/dimbrici/black-museum/issues/136)) ([a23954a](https://github.com/dimbrici/black-museum/commit/a23954a1412f2ebd3baa002948af0663cc907130))
* **merge:** undo a merge that is cut off, and drop withdrawn approvals ([#117](https://github.com/dimbrici/black-museum/issues/117)) ([8eea94c](https://github.com/dimbrici/black-museum/commit/8eea94c862cdbefac14085871c3b06f34da5deca))
* **merge:** undo the merge when its terminal is closed ([#122](https://github.com/dimbrici/black-museum/issues/122)) ([0ed4a93](https://github.com/dimbrici/black-museum/commit/0ed4a93ce6fe8c1df8269f588e8481b6446493a1))
* **orch-open:** keep the route when a package is replaced ([#137](https://github.com/dimbrici/black-museum/issues/137)) ([935cf9d](https://github.com/dimbrici/black-museum/commit/935cf9d9eda99795b59688ba66387474ac272b85))
* **orch-open:** refuse a git check that can never pass ([#135](https://github.com/dimbrici/black-museum/issues/135)) ([94677bb](https://github.com/dimbrici/black-museum/commit/94677bb622a589b78e9087c1dca4c7ead8246010))
* **orch:** check a package file when ledger_update creates it ([#87](https://github.com/dimbrici/black-museum/issues/87)) ([691ae63](https://github.com/dimbrici/black-museum/commit/691ae633e67629e9f200f40b315dd027a05f84bc))
* **orch:** close no tab unless herdr pane data says it is empty ([#82](https://github.com/dimbrici/black-museum/issues/82)) ([da06978](https://github.com/dimbrici/black-museum/commit/da06978dcf29f5df0a22fc9315b762de8a4a118b))
* **orch:** create the executor's worktree and branch at dispatch ([#83](https://github.com/dimbrici/black-museum/issues/83)) ([8c74332](https://github.com/dimbrici/black-museum/commit/8c74332db8f0004aff56b4157705361cdfae341d))
* **orch:** guard refusals say why, and the orchestrator may look with git ([#91](https://github.com/dimbrici/black-museum/issues/91)) ([dbe1bd1](https://github.com/dimbrici/black-museum/commit/dbe1bd1778c5abbe41354d07efcce8222ec46e6b))
* **orch:** merge-back needs the checks' own record of a pass ([#85](https://github.com/dimbrici/black-museum/issues/85)) ([66ca15a](https://github.com/dimbrici/black-museum/commit/66ca15aa2ea93d8d77f65cfa6ed03a3418663872))
* **orch:** refuse a report path outside the lane ([#88](https://github.com/dimbrici/black-museum/issues/88)) ([0ac3c09](https://github.com/dimbrici/black-museum/commit/0ac3c0924d6f249b1cefa4f12c9c5e98e42b1901))
* **orch:** the handoff check reads the marker where the brief says to put it ([#86](https://github.com/dimbrici/black-museum/issues/86)) ([ba3c6fc](https://github.com/dimbrici/black-museum/commit/ba3c6fcd621695e594fb66734fbeb349eafbc80a))
* **review:** let another package merge while a review runs ([#118](https://github.com/dimbrici/black-museum/issues/118)) ([8c51f53](https://github.com/dimbrici/black-museum/commit/8c51f53bb8499d3cc91d8e12c5f22dad590b7dd0))
* **sketch-design:** read Python imports in the scope check ([#141](https://github.com/dimbrici/black-museum/issues/141)) ([8906ad6](https://github.com/dimbrici/black-museum/commit/8906ad6928f969b02c94be6bb4e6a390d91f8ee0))

## [0.3.0](https://github.com/dimbrici/black-museum/compare/v0.2.0...v0.3.0) (2026-12-12)


### ⚠ BREAKING CHANGES

* rename the harness to black-museum and the yeah CLI to bm ([#62](https://github.com/dimbrici/black-museum/issues/62))

### Features

* **pi-extensions:** add ledger_update, the Orchestrator's only ledger writer ([#26](https://github.com/dimbrici/black-museum/issues/26)) ([378a198](https://github.com/dimbrici/black-museum/commit/378a1988eb6e8fade535d4b40b2d433f677a0901))
* **pi-extensions:** let a ledger correction name the section it supersedes ([#59](https://github.com/dimbrici/black-museum/issues/59)) ([5df19dd](https://github.com/dimbrici/black-museum/commit/5df19dd949c04e88abeeab97433cf2e0eea9da0d))
* rename the harness to black-museum and the yeah CLI to bm ([#62](https://github.com/dimbrici/black-museum/issues/62)) ([5a96741](https://github.com/dimbrici/black-museum/commit/5a967415618c6185a3d68d76e377f1165dd3433d))


### Bug Fixes

* **orch:** a failed herdr agent list kills no relays in orch_sweep ([#54](https://github.com/dimbrici/black-museum/issues/54)) ([77f95d1](https://github.com/dimbrici/black-museum/commit/77f95d110f9b371980e4cf1378d3fea2010557d3))
* **relay:** treat a herdr timeout as unknown, not gone; four more gaps ([#31](https://github.com/dimbrici/black-museum/issues/31)) ([2b7571a](https://github.com/dimbrici/black-museum/commit/2b7571afd850a5a69a8c1f524ca048b311f7427c))

## [0.2.0](https://github.com/dimbrici/yet-another-harness/compare/v0.1.0...v0.2.0) (2026-12-11)


### Features

* **checks:** reject AI credit and co-author trailers ([#27](https://github.com/dimbrici/yet-another-harness/issues/27)) ([f501382](https://github.com/dimbrici/yet-another-harness/commit/f50138279c222f727d41af1313c99f40bddea4c8))
* **checks:** remove footer lines from the PR body before checking it ([#43](https://github.com/dimbrici/yet-another-harness/issues/43)) ([5508eb9](https://github.com/dimbrici/yet-another-harness/commit/5508eb97a78793a480802e8c834ece572f24ce2c))
* **checks:** require Conventional Commit prefixes on branch names ([#46](https://github.com/dimbrici/yet-another-harness/issues/46)) ([e632d41](https://github.com/dimbrici/yet-another-harness/commit/e632d4195e28e94cf70616558a6d59409cbe5a71))
* **relay:** the worker's turn end completes the lane, waits are bounded ([#23](https://github.com/dimbrici/yet-another-harness/issues/23)) ([afb3720](https://github.com/dimbrici/yet-another-harness/commit/afb37207148962d521fe6572a51871a8adaab787))
* **skills:** extract house-rules from the orchestrator rulebook ([#37](https://github.com/dimbrici/yet-another-harness/issues/37)) ([9403796](https://github.com/dimbrici/yet-another-harness/commit/940379686a57cd55e8dac1c389e9696e3f738826))
* **skills:** merge the portable skills, add measure-code and sketch-design ([#33](https://github.com/dimbrici/yet-another-harness/issues/33)) ([153297d](https://github.com/dimbrici/yet-another-harness/commit/153297d95e4a648e60694eda63d97be69917a480))
* **skills:** port the workflows to settle-question and deliver-task ([#41](https://github.com/dimbrici/yet-another-harness/issues/41)) ([1484764](https://github.com/dimbrici/yet-another-harness/commit/1484764484860f6c4ae0358d00600ea2968a2ef8))
* **trial-runner:** pi skill trials on Harbor, isolated and graded ([#32](https://github.com/dimbrici/yet-another-harness/issues/32)) ([262fc4c](https://github.com/dimbrici/yet-another-harness/commit/262fc4cd6d062c22dad3e56fd52f0f6a50a1caaa))
* **write-pr:** lead with the problem and draw the structure ([#39](https://github.com/dimbrici/yet-another-harness/issues/39)) ([bf5bf4b](https://github.com/dimbrici/yet-another-harness/commit/bf5bf4bdc35784374dcecc96f861ff2f82c2f4eb))
* **yeah:** add self-upgrade verb ([#49](https://github.com/dimbrici/yet-another-harness/issues/49)) ([6455d02](https://github.com/dimbrici/yet-another-harness/commit/6455d0267d3d1f6972e4f005b5829bada2e4344d))


### Bug Fixes

* **checks:** leave the generated changelog out of markdownlint ([#29](https://github.com/dimbrici/yet-another-harness/issues/29)) ([6090497](https://github.com/dimbrici/yet-another-harness/commit/6090497113d106a60401c60ae6f2127b93627b00))

## 0.1.0 (2026-12-03)


### Features

* **framework:** add the pr-authoring skill ([#25](https://github.com/dimbrici/yet-another-harness/issues/25)) ([7098405](https://github.com/dimbrici/yet-another-harness/commit/7098405ca178b99aeabe2b5c3a5ad76bb03148a5))
* **yeah:** ship the CLI as the @dimbrici/yeah package, released by release-please ([#17](https://github.com/dimbrici/yet-another-harness/issues/17)) ([e8728d4](https://github.com/dimbrici/yet-another-harness/commit/e8728d43d5af595dd184f6b097c8f7497f1fe32a))
