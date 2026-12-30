# Redacted copies

The files listed below are copies in which every patient identifier is replaced by a code: `PID0001`,
`PID0002`, ... for patients and `EXAM0001`, ... for examination identifiers that differ from the patient identifier
(BraTS 2024 case names, and case names written as patient identifier and time-point digit in one number).
The same identifier gets the same code in every file, whatever its spelling. Codes are numbered in the sorted
order of the original identifiers. The table from identifiers to codes is not published.

Nothing else is changed: every changed line differs from the original line only by these replacements.
A time-point suffix written after a patient identifier (for example `_time1` or `_02`) is kept. No file or
folder name contained an identifier, so no file was renamed.

- In the `.tar.gz` code archives, the replacements are made inside the member files; member names, order,
  permissions and times are kept, and the archive is compressed again.
- In `Paper2_study_protocol_v6.pdf`, the replacements are made inside the text of the PDF; the byte offsets
  that the PDF format stores were updated to match.

The redacted copies show the exact logic and wording of the originals. The scripts read identifiers from the
data and from the split file, so a redacted copy will not run on the real data until the codes are replaced by
the user's own identifiers (see `docs/RUN.md`).

The original files are available from the corresponding author on reasonable request, subject to the dataset
usage agreements; each can be checked against the SHA-256 of the original listed here.

77 redacted copies, 1246 replacements.

| File in this repository | SHA-256 of the original file | SHA-256 of the redacted copy | Replacements |
|---|---|---|---|
| `code/paper2_gate0_bundle/inputs/datacheck/frozen/configs/cohorts.yaml` | `dc660cb2bd7c72d91eb52d19725395f823450fe205da3f991e437e048ab2b0c0` | `8e950428ff00f382520dd2fceb6e06a78798842bffa72967fff5f615e4cefc2d` | 17 |
| `code/paper2_radiogenomics/configs/cohorts.yaml` | `dc660cb2bd7c72d91eb52d19725395f823450fe205da3f991e437e048ab2b0c0` | `8e950428ff00f382520dd2fceb6e06a78798842bffa72967fff5f615e4cefc2d` | 17 |
| `code/paper2_radiogenomics/lambda_L2S/amend_kit/g12/inputs.py` | `f521bf392dbf02aefa573c463e847e12332e40e4059c4e988fcaf9660a1999a7` | `9697c518fe9e5dc7913a30be37ce8af61d4ebcbf21c8e460c9090b5cf4f7b89e` | 2 |
| `code/paper2_radiogenomics/lambda_L2S/project/src/radiogenomics/brats_overlap.py` | `14392b4465d15f7ed35509ed2ab380d7772b4c8dfcc04bd8bd1c90a5f39cf352` | `c4879fa6d5d2e685d7e2c3f070f64650030cb2098d4aaf91073f41000181c93e` | 2 |
| `code/paper2_radiogenomics/lambda_L2S/project/src/radiogenomics/cohorts.py` | `fdc0bc0d41723b1f6a18a5c86dda72a8b0881cab02f8b5e7e6e79d6810e64551` | `e27e4a36b7f336d066444411ba44fc3e9d8a06b4010fdd115a3cd69353b2178d` | 2 |
| `code/paper2_radiogenomics/lambda_ablation_20261228/kit/g12/inputs.py` | `efe8d6d8206405cc48fc68c64a8e671b51cf13e38a8275dede24575b58b55ff7` | `af0680d05f78bfd191f8a780eb8fbc62dddd0c7d8025ce4f86da4b89a17f9869` | 2 |
| `code/paper2_radiogenomics/lambda_ablation_20261228/kit/mac/go_ablation.sh` | `139792cc2182040ba0756f44301360b801c82e95820850ad602ee3eea4078a78` | `e7a989746ba701a5323b92836b788be1a8b5e1688513586e7655f3194049289b` | 2 |
| `code/paper2_radiogenomics/lambda_ablation_20261228/src/radiogenomics/brats_overlap.py` | `14392b4465d15f7ed35509ed2ab380d7772b4c8dfcc04bd8bd1c90a5f39cf352` | `c4879fa6d5d2e685d7e2c3f070f64650030cb2098d4aaf91073f41000181c93e` | 2 |
| `code/paper2_radiogenomics/lambda_ablation_20261228/src/radiogenomics/cohorts.py` | `fdc0bc0d41723b1f6a18a5c86dda72a8b0881cab02f8b5e7e6e79d6810e64551` | `e27e4a36b7f336d066444411ba44fc3e9d8a06b4010fdd115a3cd69353b2178d` | 2 |
| `code/paper2_radiogenomics/lambda_amend/g12/inputs.py` | `f521bf392dbf02aefa573c463e847e12332e40e4059c4e988fcaf9660a1999a7` | `9697c518fe9e5dc7913a30be37ce8af61d4ebcbf21c8e460c9090b5cf4f7b89e` | 2 |
| `code/paper2_radiogenomics/lambda_amend/go_amend.sh` | `6090708069e769225e3dd67c7dd55e61f187c97999c1678237c5dbd896f4a7bf` | `ce1d528d6877c17648593effc1e298e6ef8186100cf6a8d5f718e4e96c87f188` | 2 |
| `code/paper2_radiogenomics/lambda_amend/mac/analyse_amend.sh` | `2e401626471de27921001921296c87b370a4f1f97525378995baa9f29e411b6f` | `403303f463703ae4ae7eeae838f056af728d356a367d74bbc0763d4a37c2bf67` | 2 |
| `code/paper2_radiogenomics/lambda_amend/mac/go_amend.sh` | `e703953c3727591e2c62b6e308b14bee1d6b4acc315136685a654d38cfa45bd2` | `bbbf62e0f7bf8cc21dcec65429f4aca387b1bef308c2f2f834587f51f3c4ab9e` | 2 |
| `code/paper2_radiogenomics/lambda_amend/mac/go_nnunet.sh` | `c1dd1a5af6456de1b8aa3fe2c22e69519e78a308a713c80238a4c44a6912554c` | `305db0469e91fafde2e475ead2403640eb374a5921ee4a80c2942e3f9a16afa0` | 2 |
| `code/paper2_radiogenomics/lambda_amend/mac/go_worker_amend.sh` | `5f73ff7f63d6d65028cad3c8dfd92a7532214a8d1c22ccedaa44f2b4ab49b683` | `0e49ff297cf6a857e2c82000e805f5edb01e4e23d23a3aa252dea3e6a06e8886` | 2 |
| `code/paper2_radiogenomics/lambda_amend/mac/prepare_bundle_amend.py` | `50f889b8fc074e4a635d8e72dca398276dea85b0dddfce63a881723a54e75276` | `0b071a8ba05d541156fe5d0838a57dadba49fafd3f23e0943907c9615d08523d` | 6 |
| `code/paper2_radiogenomics/lambda_amend/mac/qc_sensitivity_indep.py` | `fdc624b23f5652cc449d39f9f9b1a3167248ee98aef5db34a902aa99bf47a4fc` | `8d0bf394fc96de0f8725d6d93ec3a59aaf12988340903afe7ddb3ff4806663c8` | 7 |
| `code/paper2_radiogenomics/lambda_amend/mac/rehearsal.sh` | `5d20e59b2df58db0bec07ea419549431db49e682c4b95188d41b7c0d23e8f194` | `3b81cbd58b5ffb6ff97a917d9cc490409074215777a6a98409eeb813fa717aeb` | 15 |
| `code/paper2_radiogenomics/lambda_final/mac/phase_b.py` | `ca5734c69189a3e73fad86b564f16ed00e1c972510866c8772f4e4123d040954` | `7407a46857be436eca319f70aefb8256901726c3455501d5b053f772d6c00884` | 1 |
| `code/paper2_radiogenomics/lambda_gate0/configs/dupcheck.yaml` | `ac0856e89a8db10d2e409997d360d368c978e579a171549919e6e6b833d14b58` | `b8838bd31cbd3f5f912190009a6811b963ba954ed954a27ee21451ceafe6cb18` | 2 |
| `code/paper2_radiogenomics/lambda_gate0/configs/duplicate_resolutions.yaml` | `18d12a5c783e184647772f2338c53fab68b9af4283a44aa1543b02b8a935df0e` | `6aa6319071284f442e76802afd3f0bbbf55ce870c6177d00ca83ee6cb5dfb48b` | 3 |
| `code/paper2_radiogenomics/lambda_gate0/g0/dup_check.py` | `821a851abf26137ece247d7eb6e1ff2f54013ebfa5a2d44bfacc3244498d51af` | `a31c3620d83d894c30ff764a506d2b8b59a4dab6e964a1a6d85449ef06394162` | 10 |
| `code/paper2_radiogenomics/lambda_gate0/g0/leakcheck.py` | `39f50314c486eaa2d9ac50ceb97f4d382e9be3fe46d49c5606b88cc344e45dfb` | `4b426ac9279e99eea748c435584810a9c3f2bbf45b92c959c1e96dc2329a6fbe` | 3 |
| `code/paper2_radiogenomics/lambda_gate0/g0/parta_checks.py` | `73591a96b500e3c8bb45e77c22951f5ea6c427b9b3693982c4d1d1ee7e7b4dd9` | `ebb2d0a581bd1948bcef0186b810bf5973ef5b8c3d8ed022fd247ee3c32767ac` | 4 |
| `code/paper2_radiogenomics/lambda_gate0/mac/feasibility_v6.py` | `d1b28ba674f242d9f22ee5faadc919152037f6538a24e87e5b380f98da5da8ff` | `163e5064ffa577d7034ddcec76d236e9248a063d1eeb8d2ae2245d1fa3944a6a` | 12 |
| `code/paper2_radiogenomics/lambda_gate0/mac/local_test.py` | `9597f3f06f03f0fdca355c1f963c2aaa14e8872045f227051006d149258e1eaa` | `4fdf1daf1ef222ce22a628bb5259e89c4d50b08e4ac5fc9cb3c6cbfdacecba8c` | 34 |
| `code/paper2_radiogenomics/lambda_gate0/mac/partc_independent_seg.py` | `75b943c87811cba594cd0814afc9ce08ad5ef714dfc88f0f6d9338a7a66a641c` | `69242383fec6c0b079878a64ab0b059be80590bcd2658b08c9369dbd6f896ca5` | 3 |
| `code/paper2_radiogenomics/lambda_gate0/mac/report1.py` | `8fbc5339e4c6a7b8f8e31246062a326a2414a3b174839c60a423732f35a08e82` | `7ef6330bea96cbc0fab445f64eed115a8ed2eb01396b8a554826c307e418b6ae` | 22 |
| `code/paper2_radiogenomics/lambda_gate12/g12/evaluate.py` | `b2692db42074fa54755ec5bfb21e4616f2add3b1bfad50efdcf0047efe89a2d8` | `e035c564e88a3bbf239d10a099021c6f8675cada8f518d428cbfac7b3520654a` | 1 |
| `code/paper2_radiogenomics/lambda_gate12/g12/inputs.py` | `c592dd667d236af739e34853fae24decb6c74ca86d878a3ebe16ffa7741ecae5` | `ea8e6c02b313de2a954874517d5ee25517b0707b822b1b1c2eab6a0e9b426736` | 2 |
| `code/paper2_radiogenomics/lambda_gate12/go_gate12.sh` | `2250a81d8de6e52bc8b348521d0971fcec17d3ef312e9b390e654bacb6243b62` | `5b43507b56cc37a8f2c63a5ca7160bbc1040f9a7056639b2dd3c4c82c071ccf4` | 2 |
| `code/paper2_radiogenomics/lambda_gate12/mac/go_gate12.sh` | `919f26cfc52d0302e73839624d94027d923a17c1d963f7c3283a174b6c068163` | `49e612f2ac6c480f59c333187a74fa7e5dc0f8615968b815b468bd025e742531` | 2 |
| `code/paper2_radiogenomics/lambda_gate12/mac/go_worker_gate12.sh` | `d22ab792badf89dbdc9eec8784f5dc76f24cfa6f99b51797d36b91b721dc1d63` | `0f8fdc57c9d3df17faf05de988e61cff2d9cc115ee955fba7e6910cff0883578` | 2 |
| `code/paper2_radiogenomics/lambda_gate12/mac/prepare_bundle_gate12.py` | `d44d26e590460ec9acb2b6d0ed420686a0e1b235d7860b02d5283f11d3e35389` | `a9d339e27c51ac6fccacaa2031790b1f8ec5fc582c8ae90cbfd1fc2abea53aab` | 6 |
| `code/paper2_radiogenomics/lambda_gate12/mac/rehearsal.sh` | `38f71fcdeb97818e26827842f6b79b94b1cc178ae9eadb6893c249f583049380` | `c89b78ad50c49f67c13e8cd6ef9f7a9e4fd0f867dfd6621f43c9c8db7a361a74` | 20 |
| `code/paper2_radiogenomics/lambda_stage6/g12/inputs.py` | `c693e58f044723dfd633511fcd159f921583c09243fa002b2fe2f6864f2b0f05` | `f4336faa385fb966c470bcb54a20b4e1a296023072a4a8b0ff39177a653b8644` | 2 |
| `code/paper2_radiogenomics/lambda_stage6/go_stage6.sh` | `aa412a2e26f1df92f675f734f1bb7f2e63ccb8233fe171a62fba982c52150bba` | `f49eb468b001e179708313a4243e5dd10dfae813cdbadb4e67f93e4ab281f4b5` | 2 |
| `code/paper2_radiogenomics/lambda_stage6/mac/analyse_stage6.sh` | `69b70700c7a6823092e7a2129fee5f203b241bd4275f46a925938a171452e2b5` | `b306dce64f716403251eaf381879e458d30edb2657e3d25d4ba8fed24b5df00c` | 2 |
| `code/paper2_radiogenomics/lambda_stage6/mac/go_stage6.sh` | `4193f693acc314a41f81dfeabcce77e88babdc8f1629a8c7e83661161822f62c` | `9d222703bb1c5deee38771b59ae0f2e8a58dc8baef7a99bf49a4290a97e068c2` | 2 |
| `code/paper2_radiogenomics/lambda_stage6/mac/go_worker_stage6.sh` | `15700dd3e6b8a5962192ecadf2c667794119571e6573e66b9d6a26b0615c697f` | `c306f717ab557a7a35d81663db686276577ca8bcb834cbf05d1e49d888e5efa0` | 2 |
| `code/paper2_radiogenomics/lambda_stage6/mac/prepare_bundle_stage6.py` | `7b96cd4dd0b81df2250e6813aaeb42862f2bec089b7af6d073397729a2796d03` | `6e69d7d00404a36f48cc658de74c7c363b17e32d4d8ef7e5cc445a364dc93247` | 6 |
| `code/paper2_radiogenomics/lambda_stage6/mac/rehearsal.sh` | `007a539ec8acc09388634b4d000b72ae57005fc6472dbdab8b1e5dc3b58aa251` | `a471e57668c01b67ea4c437ad78949b611986a1c6a1ab92930c7b1c443ad12c7` | 15 |
| `code/paper2_radiogenomics/review_prep/followup5/scripts/c4_merged_patients.py` | `25b4bb24ab8eaf375c19386dff154bfdc9d6d4c1845b400fb9d692f7173b62b7` | `fc81911ad69552490815b9819353fe808f0ccef63517fcfbc99868ba85578202` | 13 |
| `code/paper2_radiogenomics/src/radiogenomics/brats_overlap.py` | `14392b4465d15f7ed35509ed2ab380d7772b4c8dfcc04bd8bd1c90a5f39cf352` | `c4879fa6d5d2e685d7e2c3f070f64650030cb2098d4aaf91073f41000181c93e` | 2 |
| `code/paper2_radiogenomics/src/radiogenomics/cohorts.py` | `fdc0bc0d41723b1f6a18a5c86dda72a8b0881cab02f8b5e7e6e79d6810e64551` | `e27e4a36b7f336d066444411ba44fc3e9d8a06b4010fdd115a3cd69353b2178d` | 2 |
| `code/paper2_radiogenomics/tests/local/check_real_names.py` | `00d88d2f972f4cdc89d14c257b40422830c0a370ad9be50bbe4770b05801fa4b` | `ea5171310f1839728d49af3dd3cfe51ef5dc5b300af042e76550d0f550087272` | 3 |
| `code/paper2_radiogenomics/tests/local/checks.py` | `a91761043f8f208bec99336ef5e259af836af49f444a808b616de24220260820` | `95749e628fdcff5db576e401d302c5e1465766c68050ed8ae5abe118c5fe1c10` | 21 |
| `code/paper2_radiogenomics/tests/local/make_fake_data.py` | `4853c6e33ca0a54eb2897ba8457354be774737036ca876b1e63d190c66dbc4e1` | `6accc9a6c576f9992c25bcfff646eb545ab16d6098415b6cab062bb14aa86a2c` | 48 |
| `code/paper2_radiogenomics/tests/local/run_local_test.sh` | `91c0f9c4c219f1f5187b2961306f5174ee7f5e713957d511c954fdfe11d3e9ff` | `6b3bc05c7e063cb7226ec3835f9bd13d37a945acd8cf625947f03c16a0873d2d` | 3 |
| `protocol/paper2_amend_bundle/inputs/PREREGISTRATION_amend_frozen.md` | `e500099436cb6f10445a6e08c2c884e01253f8a8c7b00faae86f748cf23882b6` | `4cb6e5b0f863814518f2f2b1bb91a0bf8634567c60d3c8cc9f9a042ff4d272ca` | 35 |
| `protocol/paper2_final_prelaunch/IMPLEMENTATION_ADDENDUM_2026-12-11.md` | `6ab0d187152b20458a2cba276cd2694fe68bee54fa117e9e7550334bcf321926` | `33a1526e9dc043ed05e5187270a6c3f62b645ba5c1e50643de031ba86a648425` | 3 |
| `protocol/paper2_final_prelaunch/code_freeze_20261211_1420/lambda_final.tar.gz` | `69d4c737b74e498d7950c30d9e44d8067a3462b743a0c5776ae98cc2ec2bd205` | `df421f0489422edf798de71a86524e2364ff11824f88896c5669acaf5ea69e57` | 1 |
| `protocol/paper2_final_prelaunch/code_freeze_20261218_2207/lambda_final.tar.gz` | `5dcb0a942c59769bf8e652ef7c38427b4609eca7ea85280ab9045beb400908d9` | `585d0c0c799adce12266b93c328db0ceb82182014bf35ff3cf3fd687e4d92d4a` | 1 |
| `protocol/paper2_final_prelaunch/code_freeze_20261219_0331/lambda_final.tar.gz` | `1b445f3ea1a4b2f97e3140b6e74b635ead6692a57b18184f503dbb7798d87c17` | `51ec280b00f9328c15cbb04d43a73dd1954d8bd558713b03492671b02c39dcf6` | 1 |
| `protocol/paper2_gate0_bundle/inputs/PREREGISTRATION.md` | `c3981d04eb375806c4d1b0ada567accc5b2bfaec4edf0d396a976ea70736feb5` | `e58a8329029cbfbb4bb065ed03542d2f4b53a9a14a24b69d42c0af0af8413a4b` | 18 |
| `protocol/paper2_gate0_bundle/inputs/Paper2_study_protocol_v6.pdf` | `4646744f79939bf5e06767d40c725a15e67d2be8cd90e8cde037308210e1cc3e` | `fc71f91dae9e16b58e1f46b57a1a5b0315826f9bbfeb1c0c7511d853d70ef249` | 3 |
| `protocol/paper2_gate12_bundle/inputs/PREREGISTRATION_gate12_frozen.md` | `cbe4217303439b41b1fd2c5ab3a0349f68d3e5ff23fdf90b6a257a59a14fff18` | `c3b7d06dcd4fff5740e6832f63f4022c6983b2cf81dc5f91426b54fd84a87255` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/ADDENDUM_20261207_frozen_20261207_100616.md` | `53a1d9cf24242b904d4429d8b7fbed7f25c20947a7c9fdead2385ca9539db649` | `65c17647f2fa3f70c4b9bd8d60cd8353fc90410a3fbc0ec9248b92ce5122ed2a` | 1 |
| `protocol/paper2_radiogenomics/preregistration_frozen/ADDENDUM_DRAFT_confirmed_20261207_100616.md` | `005dc7896673f97006d5031d675b2b1dd9104ad1ab299a19413eddcbf81692b7` | `09904bafe0edf7b82f6bc60dbd3e6875a882aa8129fb03b69461451c1e7e6a4b` | 1 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_20261130_001154.md` | `36564af18a61363fc95599f5bb098e91a80f0ec7b0089aef2d58c96a5902db5e` | `4b879c5c40ba39ba724598887c1cd6b5549cbbe58c8999fb34695079e9770d40` | 26 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_amend_20261204_093415.md` | `a8a8249f63f09b436eeee7e94ca365366c37285218b77edfb29d5daae32b1db6` | `49b333c1638a6e13d93b2ad13fcbe06b1a393646f805adca089d1001187824f8` | 34 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_amend_20261204_225830.md` | `46c80c3e424de096b620a8e5b98295d01b488fee7888e31d215b3ba5dee7b644` | `f7a34cb82b83dcb80a45b1187f4dcbde9e6ad47177ca9adbf43755178760ed9c` | 34 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_090405.md` | `906dbc9fbc6fb74f2eee9e5d912b529ca70d7f25e67c33f24fd50878a7d9c574` | `882670c59ebe108d5c7b74c9faf792eeb8362623e3c263d04c494afa8f0d27a4` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_113202.md` | `49c0aa28ead8891bf5d6a7225b906b15b06155ee53bf74f30d5a78b2562df804` | `112f6cd11ff3206e9a9afc3b7976ca24364335e8647bcea70bcc38593cf8ad3c` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261130_143637.md` | `559c78bdcbef93f267325888c18f10a2ecbaafde3c5a058c3bd7aed02f2a3a5a` | `0c44a43134254bba68dfc7b2b207355432761b1b2c190123b076a7cc04721dcd` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_095431.md` | `f17146e4f0ed497097ca1ee2ba6cda569129f96a626bae58e9f7622b7d4e1f4f` | `f067edffdfc5f88549008113d04c3176f72e888bd83d70c5662c6cd3c8a79edb` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_124541.md` | `b7bc9727f5f852f5088ca22b6c36c24a1c4670bd5077993ea481434f9bc130e1` | `983fa5781e1263c0fb2642e24b54e540a176568f7f8333684d53d4f78462d259` | 30 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate0_code_20261130_001154.tar.gz` | `1536946762373170eed288e178816b1e4e820b9d637c07074c337ed3608abdf9` | `39711899965cfbc3f3f812c6a1518c0fb3a6a4813f493ac3f9bc0bb7b8be3364` | 123 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_090405.tar.gz` | `a5c545590b86e318d44cf428c7865100dd7b5b1c8d191aae76470f82c248a147` | `b13318adb5540a7b7d9560e1ebb170e0d5d41f76e2196d8ef02524ce4dd5d881` | 43 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_113202.tar.gz` | `86e2da69fb7d7c90672c75510f2dcfbb4c3f7f22e4ffc409a5393372b3535479` | `26d2ebc2c897388d34ab04e0b04f3b699ef2cd7c4f6174a09f556c8becc20dde` | 52 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261130_143637.tar.gz` | `70a8a5d0d0388d2018ac4113cb8dbf3fc3e35d7ac8f8a24fb7d909d7c6eda165` | `acae4b25b9a26fe8c1ba7277cb5368b02a7c4044fe68d3fa488b799cdf62a163` | 54 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261201_114013.tar.gz` | `38151e89da40a5742f6bea00adf3cb4c3565ea53baee1ff0651c6f61121d6e35` | `acae4b25b9a26fe8c1ba7277cb5368b02a7c4044fe68d3fa488b799cdf62a163` | 54 |
| `protocol/paper2_radiogenomics/preregistration_frozen/gate12_code_20261201_141118_helpers.tar.gz` | `0f00b384356e9a8d697eaf2e1298a306d03d7c01b3f8c6a9ae951ea2c193166e` | `cb1b62684390cca75dd0fdf70fa41c4ff0a992ce3ebe5bed9ecb2c7fa6316032` | 56 |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_095431.tar.gz` | `a984874bbcce51459e28847b843c461a8ed7ad688fb7bb24989d0e478b58efec` | `bf805a5805151604d57c0d81f066ee88da985755a2debf605865e1ebacae6ef6` | 52 |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_124541.tar.gz` | `be4ff095b08b0ed6286e9e26c8a0dd1dbfb380f1f138d0faa1bc40d6c3a89fd5` | `a0c9118981d8055162bd44d4475a3e8fc6ec58387322a580dc7b36207e8d4331` | 52 |
| `protocol/paper2_radiogenomics/preregistration_frozen/stage6_code_20261202_202229.tar.gz` | `5b0456a5b861a0628f3d308c488ba5aa8fa48de13d65f60ecd27ed0575094faf` | `2fc9919dc1c1c5f577c2cf39345bb0b9e48ea76dfc3ae7ea073bb5d52fd62397` | 52 |
| `protocol/paper2_stage6_bundle/inputs/PREREGISTRATION_stage6_frozen.md` | `9352a1df824ce3b25456e5225c89e41c32b94cdc2e162b02de22f0e4f2aecbc3` | `d8bde6e5e864d2872dbd5666ff9b6998d3c721b9308cd31dec6abf7c636df4f7` | 30 |

## Other locations of the same original files

The study kept byte-identical copies of some protocol texts in more than one folder. Only one redacted copy of
each is included; the hash records in this folder may name the other location.

| Original file (study folder) | Same original as |
|---|---|
| `paper2_amend_bundle/PREREGISTRATION_amend_frozen.before_addendum_20261207_100616.md` | `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_amend_20261204_225830.md` |
| `paper2_gate0_lambda/gate0v6_20261129_1213/PREREGISTRATION_20261130_001154.md` | `protocol/paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_20261130_001154.md` |
| `paper2_radiogenomics/lambda_L2S/frozen/PREREGISTRATION_amend_frozen.md` | `protocol/paper2_amend_bundle/inputs/PREREGISTRATION_amend_frozen.md` |
| `paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_addendum_20261207_100616.md` | `protocol/paper2_amend_bundle/inputs/PREREGISTRATION_amend_frozen.md` |
| `paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_gates12_20261201_114013.md` | `protocol/paper2_gate12_bundle/inputs/PREREGISTRATION_gate12_frozen.md` |
| `paper2_radiogenomics/preregistration_frozen/PREREGISTRATION_stage6_20261202_202229.md` | `protocol/paper2_stage6_bundle/inputs/PREREGISTRATION_stage6_frozen.md` |
