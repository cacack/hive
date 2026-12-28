# Changelog

## [0.5.23](https://github.com/cacack/hive/compare/v0.5.22...v0.5.23) (2026-12-28)


### Bug Fixes

* always print the Product owner script's own blockers ([551d4ba](https://github.com/cacack/hive/commit/551d4ba84d3063439ebd603b73617a321643a13c))
* print a Product owner blocker once when the model repeats it ([93f6309](https://github.com/cacack/hive/commit/93f63091cd1292e53bcb801e0b5d0173ea7677fd))

## [0.5.22](https://github.com/cacack/hive/compare/v0.5.21...v0.5.22) (2026-12-28)


### Features

* **reconciler:** record every change to the stop switch ([fc1ccba](https://github.com/cacack/hive/commit/fc1ccba240a0456a6c0aa0130a9b553cb9c42bc6))


### Bug Fixes

* **builder:** check the paths git applies, and read conflicts without writing files ([2f3623c](https://github.com/cacack/hive/commit/2f3623cc32499e3b890c69fc259e23e805b360ad))
* **builder:** keep the Claude token out of the session's container ([a630fd1](https://github.com/cacack/hive/commit/a630fd1b51875ac9c3b220beb797e9f58aead576))
* **builder:** read a conflict as bytes, and steadier patch and reader checks ([e7c1bda](https://github.com/cacack/hive/commit/e7c1bda47fb5e027026c05da2fc78602ff6810b7))
* **builder:** the runner runs no git on files a container wrote ([303a1ec](https://github.com/cacack/hive/commit/303a1ec9643d9d0b68a1568ceac88618dc88d0c3))
* keep stopped issues out of every session, and unseen text out of a release ([21de260](https://github.com/cacack/hive/commit/21de2600106ba9d8ebf7d69a398c5fdf9492a1fe))
* read as shown for every role, and a sturdier patch step ([a4306ee](https://github.com/cacack/hive/commit/a4306eed815a0674078799e6efb516ccbfe0d120))
* screen model output for credential shapes before it leaves a think job ([36d5043](https://github.com/cacack/hive/commit/36d5043fe7b82ed4d7ef36d3c2c2dd58561dfad3))
* the Builder, the Inspector and the Judge read each text as its page shows it ([5f2f3bd](https://github.com/cacack/hive/commit/5f2f3bd94e56de21a9ea732ca76feaac284a757f))
* the Builder, the Inspector and the Judge read what a person approved ([e2c5dcb](https://github.com/cacack/hive/commit/e2c5dcb9c0097cfe92d067b91a5213f8ad2f42c2))
* **think:** keep the file tools inside the workspace ([6890185](https://github.com/cacack/hive/commit/68901854b4feabe5e483574649a04ea1b83dd6a4))
* tighten the approval rule and keep the runner's git data from containers ([6609802](https://github.com/cacack/hive/commit/6609802b6d8389bf006f9ad136bcf280a9fd3b38))
* tighten what each role reads and what the Builder's runner touches ([27bcc82](https://github.com/cacack/hive/commit/27bcc82758af311e8b248dd3672ceabde1baf32a))


### Documentation

* fix a link in decision 0034 ([5939d37](https://github.com/cacack/hive/commit/5939d3719e01a9e72451278c960419ea05271f8b))

## [0.5.21](https://github.com/cacack/hive/compare/v0.5.20...v0.5.21) (2026-12-24)


### Features

* **builder:** run the repository's lint task before reporting ([e1f0ec1](https://github.com/cacack/hive/commit/e1f0ec1df36c11dded1ff45a853620fc4d486412)), closes [#240](https://github.com/cacack/hive/issues/240)


### Bug Fixes

* **builder:** trust the repository's mise.toml in the session ([191b574](https://github.com/cacack/hive/commit/191b574ca129d3d4a7d41f4765c7c9bdca3341a1)), closes [#239](https://github.com/cacack/hive/issues/239)

## [0.5.20](https://github.com/cacack/hive/compare/v0.5.19...v0.5.20) (2026-12-22)


### Features

* **builder:** move the Builder to Sonnet 5.6 ([d6c69da](https://github.com/cacack/hive/commit/d6c69da1b27368861997463389c77f0dd9969131))

## [0.5.19](https://github.com/cacack/hive/compare/v0.5.18...v0.5.19) (2026-12-22)


### Features

* **product-owner:** add the scheduled workflow and its policy key ([23cc7b9](https://github.com/cacack/hive/commit/23cc7b9f500217da3800831170d86adb5f0fcdd6))

## [0.5.18](https://github.com/cacack/hive/compare/v0.5.17...v0.5.18) (2026-12-21)


### Features

* add the Explorer's reusable workflow ([1a5d13b](https://github.com/cacack/hive/commit/1a5d13b7c2dde779d3896da41bd672d55dddd9ff))
* defer issue events a bot caused to the reconciler ([67d0a08](https://github.com/cacack/hive/commit/67d0a08f1e0d0a59b43096171787bc25aa1b919c))

## [0.5.17](https://github.com/cacack/hive/compare/v0.5.16...v0.5.17) (2026-12-20)


### Bug Fixes

* ask before the board skill opens a tmux pane ([5215e93](https://github.com/cacack/hive/commit/5215e93596aeb7ba3db03b2e66c8c9e6e9fb8f96))
* ask before the board skill opens a tmux pane ([1169a7d](https://github.com/cacack/hive/commit/1169a7ddabd45281b50f9898a76a7760f8ddb233))

## [0.5.16](https://github.com/cacack/hive/compare/v0.5.15...v0.5.16) (2026-12-20)


### Features

* ship the board with the beekeeper plugin ([c1f97b3](https://github.com/cacack/hive/commit/c1f97b3f0949c0394fdad0217f6118dfcbeebecc))
* ship the board with the beekeeper plugin ([33b9dce](https://github.com/cacack/hive/commit/33b9dce1b5701462079772caaa95ed025e3a64f1))
* show built issues with evidence due in the board's Verify column ([3f393dc](https://github.com/cacack/hive/commit/3f393dc8ab0d10b682434f3b295fb7b5657aecab))


### Bug Fixes

* **deps:** bump CLAUDE_CODE_VERSION to 2.1.336 ([d312359](https://github.com/cacack/hive/commit/d312359de10a90fafb2bf54931182756928889f6))
* **deps:** bump MISE_VERSION to 2026.12.3 ([f1f04c3](https://github.com/cacack/hive/commit/f1f04c3bdcaff6d08ffb9f158f308b0a98c3f6db))

## [0.5.15](https://github.com/cacack/hive/compare/v0.5.14...v0.5.15) (2026-12-16)


### Bug Fixes

* post a dependency bump review's verdict as a check run ([db429f6](https://github.com/cacack/hive/commit/db429f6d0bbe2177e6636add422faecc3b923bf8))

## [0.5.14](https://github.com/cacack/hive/compare/v0.5.13...v0.5.14) (2026-12-16)


### Features

* add the Explorer's charter, schema and act script ([6d9bddf](https://github.com/cacack/hive/commit/6d9bddfb99dde84fb8532ee7149e4d7521494029))
* add the Product owner's ranking scripts, charter and schema ([5b34831](https://github.com/cacack/hive/commit/5b34831923af102e908dad41a879b7c3e2e40eda))
* limit how many Builder runs are in flight ([5f37d52](https://github.com/cacack/hive/commit/5f37d528c245dc22649655488ebdcf10eeb2ddf4))
* merge the default branch into a rework before the session ([844378c](https://github.com/cacack/hive/commit/844378cf89cf13bda83250475b24fae1f5254171))
* review Dependabot bumps against hive's controls ([26ee2fe](https://github.com/cacack/hive/commit/26ee2fe3ca24db3a6fae63c045baac4a0a9d81fd))
* rewrite conventional Builder PR titles under builder.pr_title = "plain" ([763cd1a](https://github.com/cacack/hive/commit/763cd1a073ad1df410470355cff982809e9c1f92))
* ship the beekeeper skill as its own plugin in a hive marketplace ([2d3b70b](https://github.com/cacack/hive/commit/2d3b70b9ec8c621ee15b473b794d06ba8c0818b3))
* start a rework from a maintainer's "Request changes" review ([9592fac](https://github.com/cacack/hive/commit/9592faca2fc5502499270255a3cf7c14bc19c921))


### Bug Fixes

* drop builder.pr_title until the pins reach a release that knows it ([121d772](https://github.com/cacack/hive/commit/121d7726e09a7114d5eb29fee5455c50a4a2716a))
* list every triaged issue and keep known blockers in the ranking ([9263848](https://github.com/cacack/hive/commit/9263848e136b6eb435e67ccd3975a78b0938f640))
* reject Explorer output the pre-screen would hold ([832acaf](https://github.com/cacack/hive/commit/832acafaa3bc20bbb3dabd05c1a17e8902680a29))
* restore the issue's state when the review relay can't start the Builder ([62a1522](https://github.com/cacack/hive/commit/62a15228c22f811a3eb476601bfc976a74d656fa))
* scan all of builder.yml for pins and keep going past a failing pin ([a339fee](https://github.com/cacack/hive/commit/a339feedc6669f422bec19c75280311c3ba2aac0))
* start waiting ready issues when no build limit is set ([435a2c3](https://github.com/cacack/hive/commit/435a2c35262bc8a92940ff68f1f0d2f320027d7e))
* stop a rework's merge on workflow changes and catch marker-less conflicts ([b2422a5](https://github.com/cacack/hive/commit/b2422a58720c2b133248fa21613df17086f20ee7))


### Documentation

* accept the Explorer record as 0031 and link cacack/hive[#181](https://github.com/cacack/hive/issues/181) ([0f67882](https://github.com/cacack/hive/commit/0f67882a033fb41d5d3142ded2dedb48dcfaac50))
* decide how the Product owner ranks the backlog ([602c6f9](https://github.com/cacack/hive/commit/602c6f96a52310639a9a2cc9b0ca159600a1e316))
* fix 0024 off-switch and first slice per review ([da8b67b](https://github.com/cacack/hive/commit/da8b67b3f38cbff62336ef33dd7c63e29bd7462b))
* keep spike criteria to what the Builder can deliver ([ca0453c](https://github.com/cacack/hive/commit/ca0453c9d64649fb39223d64d1bd21f5ccb0e361))
* list every reusable workflow in the license exemption ([5dc11a4](https://github.com/cacack/hive/commit/5dc11a4422b65cfc4b8a7d756d22cd187eade84c))
* point 0024's first slice at the runbook and cacack/hive[#180](https://github.com/cacack/hive/issues/180) ([7405c48](https://github.com/cacack/hive/commit/7405c48097ffe98edcca2247588c6ab9bf502f5a))
* record the Explorer as the role that recommends improvements ([f6d00c2](https://github.com/cacack/hive/commit/f6d00c2a180a9be9e800773438264e8073c06c1c))
* renumber the Product owner record to 0030 after merging main ([4e60c70](https://github.com/cacack/hive/commit/4e60c70ac6f55d4908fe50a56d329f43175a20c9))
* say how a repository installs the beekeeper plugin ([d0ca310](https://github.com/cacack/hive/commit/d0ca310dc305aec83c382ec59169694c5b227ea0))
* use a tag placeholder in the beekeeper install example ([485e7de](https://github.com/cacack/hive/commit/485e7de82045a28e754d097f99346bd1817586f7))

## [0.5.13](https://github.com/cacack/hive/compare/v0.5.12...v0.5.13) (2026-12-15)


### Features

* a hive-stop label stops every role on a repository ([9c921c5](https://github.com/cacack/hive/commit/9c921c5ca22aa37c02cfd167c814b2ecc1b6ca50))
* a product owner view on the board, with blocked cards in red ([aea0a88](https://github.com/cacack/hive/commit/aea0a880b8ae11912abeebc1a0836031e52f6fb5))
* a terminal Kanban board of the hive's work ([6564e2b](https://github.com/cacack/hive/commit/6564e2b87b31a23dd1f1e79d7abdca9bcd5882c0))


### Bug Fixes

* a retried Inspector run finishes a label move its review left undone ([28795f4](https://github.com/cacack/hive/commit/28795f4bb422d21e117d28fae639996bae5b335c))
* **deps:** count rejected downloads toward the 200 MB total ([66461f2](https://github.com/cacack/hive/commit/66461f2949aa6ef0edfc413c103813b7c9448118))
* stop switch ignores case and also guards the Builder's claim ([2079145](https://github.com/cacack/hive/commit/2079145e495754908cedfee3a9eab9d5a4c977be))
* the Builder's claim removes triaged, leaving one state label ([952fb6e](https://github.com/cacack/hive/commit/952fb6ed620f678b7c9d85e0199883172e358233))
* tighten the Inspector relabel after panel review ([92e1302](https://github.com/cacack/hive/commit/92e1302bb4e7938e2dfac533c97137e7bac645fe))

## [0.5.12](https://github.com/cacack/hive/compare/v0.5.11...v0.5.12) (2026-12-15)


### Features

* **planner:** draft acceptance criteria to the issue standard ([ce725fe](https://github.com/cacack/hive/commit/ce725fe1b5dc0db4da4f06e7ab28b0163333ec5c))


### Bug Fixes

* allow an at sign inside a code span in the plain-text check ([b4d765f](https://github.com/cacack/hive/commit/b4d765f7a0a3e3ba20bf67a1d14e9dd458c9adce))
* **planner:** state the limit of five criteria in the charter ([cf7075a](https://github.com/cacack/hive/commit/cf7075a6effd389a137320e3a2b9637890f7bfa9))

## [0.5.11](https://github.com/cacack/hive/compare/v0.5.10...v0.5.11) (2026-12-14)


### Bug Fixes

* don't restore a memory file that imports other files ([e213ba1](https://github.com/cacack/hive/commit/e213ba1a7072fa956575de7ede1fafac0e1edfe3))
* give the reviewers the default branch's memory files, not the head's ([8165c91](https://github.com/cacack/hive/commit/8165c9164ab24d6921c432d92cba76821cf00cc2))
* keep planted and guidance files out of the reviewers' dependency source ([14701ee](https://github.com/cacack/hive/commit/14701ee4838d4534cf7fee28ab9eff7d5337babd))
* log every restored memory file when one can't be read ([fd7bcc4](https://github.com/cacack/hive/commit/fd7bcc4409149c84fc3397c87f9182ec0fe7a384))


### Documentation

* add decision record 0022 on reviewers reading dependency source ([757c1b5](https://github.com/cacack/hive/commit/757c1b5d00f1bee628be586b143907b9bc79f821))
* add the beekeeper's loop and a skill that runs it ([5193805](https://github.com/cacack/hive/commit/5193805230d5e8495c16c651747d546e778f0452))
* have the beekeeper skill brief each decision in the session ([cc90189](https://github.com/cacack/hive/commit/cc90189c597b05759f10ed351b90ee728e4eecce))
* route "what's next" to the beekeeper skill in this repository ([4f57459](https://github.com/cacack/hive/commit/4f57459a19a66abef1ae7a7ac7ff9ce50cefcce9))
* say what each unexpected policy line means ([2f6485c](https://github.com/cacack/hive/commit/2f6485c75b872dcb1effb7a69369c81484acd2f3))

## [0.5.10](https://github.com/cacack/hive/compare/v0.5.9...v0.5.10) (2026-12-14)


### Features

* give the Builder's posts the shared shape and a question field ([0b772ea](https://github.com/cacack/hive/commit/0b772eacb79e1a4cf1d48136321aafc6f6ce2ea2))
* give the Inspector's posts the shared post shape ([4f14149](https://github.com/cacack/hive/commit/4f14149c9b95d2ecc12d909d3a91db9268fae841))


### Bug Fixes

* keep model text off new lines and name session errors in posts ([b88658a](https://github.com/cacack/hive/commit/b88658ad9d566fd753e13fecb9def996843691d0))


### Documentation

* **brand:** add marks for the five planned roles ([c190837](https://github.com/cacack/hive/commit/c19083701dda7979f07918e32c0f13ee258b0ac6))

## [0.5.9](https://github.com/cacack/hive/compare/v0.5.8...v0.5.9) (2026-12-14)


### Features

* **judge:** render the Judge's posts in the decision 0021 shape, with snapshot tests ([758bfd8](https://github.com/cacack/hive/commit/758bfd8fde23068a8d5965f5493ad3c00e1c630c))


### Bug Fixes

* **judge:** label the Judge's reasons and who must act, and say merging rather than merged ([758bfd8](https://github.com/cacack/hive/commit/758bfd8fde23068a8d5965f5493ad3c00e1c630c))
* **judge:** go back to claude-code-action 1.0.296; the 0.5.8 hold rested on a wrong diagnosis, the failures were the workspace's credit running out ([b601aff](https://github.com/cacack/hive/commit/b601affc791dd8e979a7ddda92317c6f3a5ea1a8))

## [0.5.8](https://github.com/cacack/hive/compare/v0.5.7...v0.5.8) (2026-12-14)


### Features

* **agents:** give every role one writing standard for its output ([127d812](https://github.com/cacack/hive/commit/127d8129c5df53ef441433f5acc367c6b70155d5))


### Bug Fixes

* **judge:** hold claude-code-action at 1.0.290 for the Judge ([b6c2af4](https://github.com/cacack/hive/commit/b6c2af4b5b8d2c4259675098dd01ee85e2b980ca))


### Documentation

* **brand:** add marks for hive and its GitHub identities ([19e0369](https://github.com/cacack/hive/commit/19e0369dc0b021fb3e8249560d73ceb997c4ce55))

## [0.5.7](https://github.com/cacack/hive/compare/v0.5.6...v0.5.7) (2026-12-14)


### Bug Fixes

* **builder:** allow Docker Hub's S3 layer host in the think job ([99ec613](https://github.com/cacack/hive/commit/99ec613a94da8570ab617c58970d6f16d8e1fff5))
* **builder:** title the pull request by the repository's rule, separately from the commit subject ([989182b](https://github.com/cacack/hive/commit/989182b186dd6690e0f939ecc0ae2a5ced8dd3a1))
* make commit_patch identity independent of git env vars ([a3a98e4](https://github.com/cacack/hive/commit/a3a98e443affaa9baa0bec8db0dd3bbb6922fd8c))


### Documentation

* **agents:** tell roles to describe links, not quote them ([ac04420](https://github.com/cacack/hive/commit/ac04420cac80dc3999811945ed30d64b0859c2db))
* decide a writing standard and a post shape for the roles ([50e4818](https://github.com/cacack/hive/commit/50e481831346acc87cbec15dc406507c9acbcf1b))

## [0.5.6](https://github.com/cacack/hive/compare/v0.5.5...v0.5.6) (2026-12-14)


### Bug Fixes

* accept code-span placeholders in Builder and Inspector ([18ab9cb](https://github.com/cacack/hive/commit/18ab9cb7aff00309cb12062a89b9c0ac46dbbf90))
* **builder:** let a repository list the hosts its setup needs ([431a687](https://github.com/cacack/hive/commit/431a687854c5158d0a581a2f510cd8ee9dd2e683))


### Documentation

* explain the model, stigmergy and the beekeeper ([72e5fa8](https://github.com/cacack/hive/commit/72e5fa89f5e8786505fc99099db41956546f845f))
* link marker comments to 0005, fix new-role claim ([ea41106](https://github.com/cacack/hive/commit/ea411060d10535fa104c7f0d30dfb9312c902598))
* record which skills roles share with the maintainer's workflow ([6590ff1](https://github.com/cacack/hive/commit/6590ff10477b5cb351a42f53a71dc676ad80a732))
* **usage:** create the inspected label in the Inspector step ([fa0b22a](https://github.com/cacack/hive/commit/fa0b22a904f00bbeef8c9e632ea43c40fa4d1a86))

## [0.5.5](https://github.com/cacack/hive/compare/v0.5.4...v0.5.5) (2026-12-13)


### Bug Fixes

* let the reconciler start the Planner ([0e3d752](https://github.com/cacack/hive/commit/0e3d752295f3deeb1216dacb0246764b784499bb))


### Documentation

* record that hive runs its own roles on this repository ([96f9f54](https://github.com/cacack/hive/commit/96f9f54c09f40a3bf8682a40ef8bd00a53d52687))

## [0.5.4](https://github.com/cacack/hive/compare/v0.5.3...v0.5.4) (2026-12-12)


### Bug Fixes

* **planner:** allow angle-bracket placeholders inside code spans ([7cd932a](https://github.com/cacack/hive/commit/7cd932a300777b74642601fd721b591ff8c7a25b)), closes [#23](https://github.com/cacack/hive/issues/23)
* **planner:** reject an @-mention that follows a backtick ([0afbb4e](https://github.com/cacack/hive/commit/0afbb4e6d4f10f8a4fd05066cdddc2fc9f117851)), closes [#57](https://github.com/cacack/hive/issues/57)


### Documentation

* add a rollout runbook for onboarding and upgrading a repository ([9a62739](https://github.com/cacack/hive/commit/9a627398281f912dfc698b960c153309b21e5963)), closes [#59](https://github.com/cacack/hive/issues/59)
* correct the rollout runbook after panel review ([8be0ad0](https://github.com/cacack/hive/commit/8be0ad06de9c1958da6a694549e4560fc4230941)), closes [#59](https://github.com/cacack/hive/issues/59)

## [0.5.3](https://github.com/cacack/hive/compare/v0.5.2...v0.5.3) (2026-12-12)


### Features

* add per-repository policy file loader ([354877f](https://github.com/cacack/hive/commit/354877fd39f53bf66af6aa94a50deb7bf6357077)), closes [#39](https://github.com/cacack/hive/issues/39)
* **inspector:** add a pull-request mode for human pull requests ([48c55dd](https://github.com/cacack/hive/commit/48c55dd60f339a0ea308d27ed50519bc8ce06a67)), closes [#40](https://github.com/cacack/hive/issues/40)
* **inspector:** review a person's pull request on request ([5355f74](https://github.com/cacack/hive/commit/5355f7473b04cef9a6e54630cb610c2854a9674d)), closes [#40](https://github.com/cacack/hive/issues/40)
* read each role's policy from .github/hive/hive.toml ([6ef1322](https://github.com/cacack/hive/commit/6ef132259acacb437a2de9c382c679f366f36be0)), closes [#39](https://github.com/cacack/hive/issues/39)


### Bug Fixes

* **inspector:** only a missing pull request is a gate skip ([5686267](https://github.com/cacack/hive/commit/568626791bb524eb2da4950136ce995a66b3ba73)), closes [#40](https://github.com/cacack/hive/issues/40)
* let the triggering App start the Inspector and the Judge ([6780f9a](https://github.com/cacack/hive/commit/6780f9ac743374294fee6a20aac9e89b00a7b61c))
* let the triggering App start the Inspector and the Judge ([9c34cbb](https://github.com/cacack/hive/commit/9c34cbbf7e3a5727e3074964c3a5d581596fbdc4))

## [0.5.2](https://github.com/cacack/hive/compare/v0.5.1...v0.5.2) (2026-12-12)


### Bug Fixes

* **judge:** merge with a prose body so changelogs don't list changes twice ([e736a19](https://github.com/cacack/hive/commit/e736a19ae553e01218e67b246fd9ac4716ddabb4))


### Documentation

* add flows page and bring role docs up to v0.5 ([3457f40](https://github.com/cacack/hive/commit/3457f401acf5084aa248491f1f491ee3aade0c3a))
* describe the dependency source the reviewers read ([b40b8c6](https://github.com/cacack/hive/commit/b40b8c68c02b09fad9afc6a3f8aabbcdad6d9aa1))

## [0.5.1](https://github.com/cacack/hive/compare/v0.5.0...v0.5.1) (2026-12-12)


### Features

* let the Inspector and Judge read dependency source ([cd3c878](https://github.com/cacack/hive/commit/cd3c878507bdd9b0aa53d5c89c3b9bd880d88f62))

## [0.5.0](https://github.com/cacack/hive/compare/v0.4.1...v0.5.0) (2026-12-12)


### chore

* release 0.5.0 ([4e45b4f](https://github.com/cacack/hive/commit/4e45b4f957b99c5f579afd33d2a097d6f95c321f))


### Features

* Judge role (decision 0015); reconciler trusts the hive's Apps ([f4bec6f](https://github.com/cacack/hive/commit/f4bec6f9546f6b7fa607f7ed8491d85429c4d925))

## [0.4.1](https://github.com/cacack/hive/compare/v0.4.0...v0.4.1) (2026-12-12)


### Bug Fixes

* record the think job's cost when an act job fails ([7f6d12a](https://github.com/cacack/hive/commit/7f6d12a5a021e5c5a15812812f8693327218ae09))

## [0.4.0](https://github.com/cacack/hive/compare/v0.3.1...v0.4.0) (2026-12-12)


### chore

* release 0.4.0 ([7f2c0f7](https://github.com/cacack/hive/commit/7f2c0f7b568f5ccf78b33884ed91c86ac028539e))


### Features

* Builder rework (decision 0012) ([c43d410](https://github.com/cacack/hive/commit/c43d410063465e76fc06c518eeea937fefdd959d))
* Inspector role with the human-merge path rule (decisions 0013, 0014) ([8f664f4](https://github.com/cacack/hive/commit/8f664f45d44e047b54e5a1148fb953b48814a389))


### Bug Fixes

* keep Builder-written Claude Code config out of other roles' sessions ([75b710f](https://github.com/cacack/hive/commit/75b710fefc9df62a6f9a50ba2b717776d90603c3))


### Documentation

* decision 0015, the Judge rules on merge and scripts keep a veto ([c9e0111](https://github.com/cacack/hive/commit/c9e0111412eb47ba9384a640cd8f7e712f94640a))
* decisions 0012-0014 (rework state, Inspector, human-merge paths) ([520f293](https://github.com/cacack/hive/commit/520f2936816476105376bc2e795c5259b8d75e78))
* Inspector adoption, overview, runbook ([e4e1228](https://github.com/cacack/hive/commit/e4e12282018dab0859b0ffaaafb1d245f74bf463))

## [0.3.1](https://github.com/cacack/hive/compare/v0.3.0...v0.3.1) (2026-12-12)


### Bug Fixes

* apply the Builder's patch by absolute path ([b0bb75d](https://github.com/cacack/hive/commit/b0bb75ddf02d579a734511e748a7f1095ba393d9))
* Builder callers pass the App secrets by name; flag a human when act fails early ([00878cd](https://github.com/cacack/hive/commit/00878cdea91c7cae6372a3e281b64bdbf6219f34))

## [0.3.0](https://github.com/cacack/hive/compare/v0.2.3...v0.3.0) (2026-12-12)


### chore

* release 0.3.0 ([7555f2a](https://github.com/cacack/hive/commit/7555f2aefb87122eb3d897b57415e7ffff788367))


### Features

* Builder role (v0.3) - container think job, PR preflight, App-token act job ([c07b7dc](https://github.com/cacack/hive/commit/c07b7dcc6e03050d4663e15b0d743f8ec71e5430))


### Bug Fixes

* allow Docker Hub's CDN host ([8be8f84](https://github.com/cacack/hive/commit/8be8f849915bfa67bad78cd6b9f6691a7d04601c))
* uv uses its cache only inside the Builder container ([fffe354](https://github.com/cacack/hive/commit/fffe354bc11bd1a6b82904a79473234af40b4914))


### Documentation

* 0011 adds mise, in-session review, rework cap and PR preflight ([4f17772](https://github.com/cacack/hive/commit/4f177724deeb1968cfd3df26b4e07e9d01cc533d))
* 0011 moves the Builder into a container, with spike results ([c83989c](https://github.com/cacack/hive/commit/c83989c52629302e2b5ceef2ff1627666f239cc4))
* Builder adoption, overview, runbook; accept 0011 ([3405b50](https://github.com/cacack/hive/commit/3405b5065ef131afa88ea7830acdd0ac01ee13bc))
* note that GitHub runs schedules late ([cfeb410](https://github.com/cacack/hive/commit/cfeb4100384a8274c13591d24597102fd23e1677))
* propose the Builder's sandbox and handoff (0011) ([c429b98](https://github.com/cacack/hive/commit/c429b98782a7c68e620156c355e95afe208609fc))
* runbook for a Builder that stopped before pushing ([cedc1fb](https://github.com/cacack/hive/commit/cedc1fb5a2f5f6ced685b55ae08d94d5651629d6))

## [0.2.3](https://github.com/cacack/hive/compare/v0.2.2...v0.2.3) (2026-12-09)


### Bug Fixes

* list only the labels a Planner run adds ([0fe6a9d](https://github.com/cacack/hive/commit/0fe6a9d38643768cf53acf8f02547a0bdbcdfbcc))

## [0.2.2](https://github.com/cacack/hive/compare/v0.2.1...v0.2.2) (2026-12-09)


### Features

* pre-screen issues and rate-limit new ones before any AI runs ([a2149cb](https://github.com/cacack/hive/commit/a2149cbcdf6bc961be468747f4e2d0dfb06e214c))

## [0.2.1](https://github.com/cacack/hive/compare/v0.2.0...v0.2.1) (2026-12-08)


### Features

* print a run record from every Planner run and sweep ([f7e0bbe](https://github.com/cacack/hive/commit/f7e0bbe8fd52f6ca388fc3abd285bba8104d1ff6))

## [0.2.0](https://github.com/cacack/hive/compare/v0.1.1...v0.2.0) (2026-12-08)


### Features

* add the reconciler ([662a781](https://github.com/cacack/hive/commit/662a7818857c64d8cb3a2a8d6f3c960353c0249e))


### Documentation

* design the reconciler ([7685f6a](https://github.com/cacack/hive/commit/7685f6aaf0f1a487ca677816245f6f2b215aeadd))
* keep pull request titles plain ([b876c98](https://github.com/cacack/hive/commit/b876c9855afa5395e2e9af6110cdca0734b99a45))
