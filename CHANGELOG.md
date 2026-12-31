# CHANGELOG

<!-- version list -->

## v0.5.0 (2026-12-31)

### Bug Fixes

- A failed search of the Discussions hides no issue nor pull request
  ([`12beda6`](https://github.com/Toilal/pacenotes/commit/12beda641dc77cf60ad7dbbc0ca7d9a2c2a01587))

- In the Discussion of another, only the conversations the user wrote in wait on them
  ([`fae171d`](https://github.com/Toilal/pacenotes/commit/fae171d2cca5f59d0a38d6bd511e60d84d2db62c))

### Features

- Follow upstream's GitHub Discussions, and reply there
  ([`9d6ad5b`](https://github.com/Toilal/pacenotes/commit/9d6ad5bc20176c3103f1e59a1a708371540c888e))


## v0.4.0 (2026-12-31)

### Bug Fixes

- A branch not known or moved where a push goes is told with what reads it and what it lost
  ([`96ea448`](https://github.com/Toilal/pacenotes/commit/96ea44818ba87031af6bb8a0300564e3d3058461))

- A branch rewritten while the user's pull requests are read is read again
  ([`2b28835`](https://github.com/Toilal/pacenotes/commit/2b288359684db6de28695c88e8e53dd9f89ac3c4))

- A commit made while a push runs is not taken for one origin has
  ([`c2ac8ab`](https://github.com/Toilal/pacenotes/commit/c2ac8abf66237ca3f483db061dae4058b7fc6684))

- A pull request built on a branch of another repository is said not to follow it
  ([`3a240cb`](https://github.com/Toilal/pacenotes/commit/3a240cbc275224bab36091b3a53eeb5a978c4393))

- A pull request is pushed by its number with any git, over a commit its branch held
  ([`b12556d`](https://github.com/Toilal/pacenotes/commit/b12556dfe438d742a3091b1a78cfb0124732c000))

- A pull request is updated by its number with a release under way
  ([`aed424c`](https://github.com/Toilal/pacenotes/commit/aed424c74df44c7d35ef50c25e0435d18966293e))

- A pull request that closes an issue is updated as that issue is, its branch left unfetched
  ([`b85adbf`](https://github.com/Toilal/pacenotes/commit/b85adbfabbaeabccf967bd192ae5f15349cac011))

- A pull request that holds none of the commits of the branch it targets can follow it
  ([`9066b39`](https://github.com/Toilal/pacenotes/commit/9066b39431ecd7bad9a3aa039a0b12e21b9601ea))

- A pull request tied to another open one is left as it is, never updated
  ([`1d27857`](https://github.com/Toilal/pacenotes/commit/1d27857374a6799f1b7ee3f900f3ed6e54600a3a))

- A pull request updated or not, its worktree is left before the next one
  ([`20d29f0`](https://github.com/Toilal/pacenotes/commit/20d29f0c081ef3dab9ff17af8bdf4f74a04738d9))

- A pull request whose branch is missing on origin ties the others
  ([`b07cc82`](https://github.com/Toilal/pacenotes/commit/b07cc82e5e3cd1ae0c4867fef784dde0f839aeb1))

- A pull request with commits removed from origin says how its update can go on
  ([`34ca921`](https://github.com/Toilal/pacenotes/commit/34ca921c02356f547216a662ad85709699d60612))

- A pull request's branch whose name no worktree takes is worked on under its number
  ([`23fafcb`](https://github.com/Toilal/pacenotes/commit/23fafcb6150f90c9d70c07b804a95450b7474b44))

- A push address is read through origin's proxy, and by a git older than 2.31
  ([`d3bcbb5`](https://github.com/Toilal/pacenotes/commit/d3bcbb51f7d7364417c3faff2574fb51b61aaa14))

- A push keeps the commit it goes over as read, so that a mirror bringing it back is not taken for a
  removal
  ([`3115964`](https://github.com/Toilal/pacenotes/commit/31159649c888f99f5060526a02ac6f3cf71032f7))

- A push never drops a commit of origin that the branch never held
  ([`4df70a5`](https://github.com/Toilal/pacenotes/commit/4df70a5cce717a6a8c4dbe140fc79784b398eb0e))

- A push never moves the author's branch nor needs a recent git, and an update names what it takes
  off
  ([`91ff02f`](https://github.com/Toilal/pacenotes/commit/91ff02f6302cb3f6728f6794bd6abf1cc35cbcf7))

- A push reads origin's branch first, and puts back nothing removed from it
  ([`40a29ee`](https://github.com/Toilal/pacenotes/commit/40a29eefca9f86bcc48cc3c13f10cd69791319ef))

- A push refused by a hook says so when origin's branch was taken in by hand
  ([`dbcb032`](https://github.com/Toilal/pacenotes/commit/dbcb032405284367dc73d7632f7701f87010c785))

- A refused push names what origin lost, and tells to put back only what was never pushed
  ([`9103e23`](https://github.com/Toilal/pacenotes/commit/9103e236046473d9ec0a1b53dd67db182f4fbcbc))

- An issue that cannot be read stops the branch of its pull request from being named
  ([`6ed0c1a`](https://github.com/Toilal/pacenotes/commit/6ed0c1aef4103e61037002f706edf2449125865f))

- An update by an issue's number goes on when its branch moved where a push goes
  ([`653886d`](https://github.com/Toilal/pacenotes/commit/653886d97d6e21253503bb88bca3a4962ed78573))

- An update leaves a pull request with commits both dropped here and to take in
  ([`749ef05`](https://github.com/Toilal/pacenotes/commit/749ef056824b760dcbbd5ab05a96cf5e9a8cf00e))

- An update names the commits of a branch put back on a newer base before it drops them
  ([`ead104e`](https://github.com/Toilal/pacenotes/commit/ead104ead58c5587fd6a79e18aa2104dda65bf34))

- An update never brings back a commit removed from origin, and a push is judged where it goes
  ([`6d3a2bb`](https://github.com/Toilal/pacenotes/commit/6d3a2bbe232fc58a11b966cbf40e92ee36e0ae16))

- An update takes in what origin's branch has, in the checkout already on it
  ([`91c7583`](https://github.com/Toilal/pacenotes/commit/91c75834c9699226549bfe9efa2dc9cb1228e50b))

- Autonomy is handed on to the update of the pull requests below
  ([`619fba6`](https://github.com/Toilal/pacenotes/commit/619fba654b8b662c20c0ad930e8451d10215137e))

- Commits a lagging mirror still has are not taken for removed ones
  ([`5b594e0`](https://github.com/Toilal/pacenotes/commit/5b594e0ae52ea45e1b98ada9b94d3282956fcbcb))

- No native review is asked for on a pull request when reviews are turned off
  ([`c028744`](https://github.com/Toilal/pacenotes/commit/c028744e91261ed2c25ae76db73b576090d604f7))

- The base of a pull request is read without moving the ref a push of that branch goes by
  ([`639b8f5`](https://github.com/Toilal/pacenotes/commit/639b8f515e01cbb12d278cab6330847b54d57f63))

- The base of a pull request updated by its number is fetched, whichever it is
  ([`3e840ba`](https://github.com/Toilal/pacenotes/commit/3e840ba955783623eb5b0c38a4ba9d6c8f48bf38))

- The branch of an issue's pull request is named when origin lacks it
  ([`b301aa2`](https://github.com/Toilal/pacenotes/commit/b301aa22d508001457ef8f76fc415e7accf6d855))

- The native review of a pull request built on another leaves out the commits below it
  ([`9728233`](https://github.com/Toilal/pacenotes/commit/97282333a1430c3c313d76fb8ca6d38ebd879b02))

- Two pull requests are compared in the repository origin is fetched from, never tied by a mirror
  that lags
  ([`bd884a7`](https://github.com/Toilal/pacenotes/commit/bd884a7ae4c49cac8dc3aa619ee68d585f23554d))

- Two pull requests that share commits are said so whichever was opened first
  ([`7b49cfb`](https://github.com/Toilal/pacenotes/commit/7b49cfb8b76ecef8e1c4eeae7629ccfdd629cd04))

- Updating a pull request publishes and drops nothing its author kept here
  ([`6f00de4`](https://github.com/Toilal/pacenotes/commit/6f00de4273b4e41da27ffaa5ff16996becb27b1b))

- What origin lost is told whichever address read it, but not what this clone replaced there
  ([`36d934a`](https://github.com/Toilal/pacenotes/commit/36d934adda5f0f35b6866d4aaa1de2af63233a34))

- Which pull request is below another is told by targets and whole histories alone
  ([`ff283ea`](https://github.com/Toilal/pacenotes/commit/ff283ea8d43df048de21fa09309c1cb113f5f702))

### Features

- Update a pull request by its number, offered before fork-integrate builds
  ([`2826ca6`](https://github.com/Toilal/pacenotes/commit/2826ca6699e549d9874fa798864b7329320457e8))


## v0.3.1 (2026-12-30)

### Bug Fixes

- A bare clone's issue worktree is never taken for the main checkout by the skills
  ([`84d2858`](https://github.com/Toilal/pacenotes/commit/84d28583f626844c289e656067dd7b5e6ae7a5f0))

- A fork's deleted notes are set aside only once a change is written, never dropped
  ([`c5b5615`](https://github.com/Toilal/pacenotes/commit/c5b56156fea45d27ebc2e59bfbdfc0ecc3683ab8))

- A last fetch gone while origin is asked again no longer keeps the notes from being pushed
  ([`44ee523`](https://github.com/Toilal/pacenotes/commit/44ee523269f8c7e9536cd2e55648c47c059d0784))

- A note committed is said kept when a branch on origin leaves no room for its push
  ([`1fa0d2e`](https://github.com/Toilal/pacenotes/commit/1fa0d2e87f3ff39552ec585e0c040be3ce41011a))

- An issue GitLab shows as a work item keeps its merge request
  ([`0c2e91f`](https://github.com/Toilal/pacenotes/commit/0c2e91f817dcf76506568460fbb97b729c360907))

- Codex's merge gives the commands that remove a worktree it leaves
  ([`f8e577e`](https://github.com/Toilal/pacenotes/commit/f8e577edb5efebbb4165f61091edeba029127bc5))

- Fork unset gives a command that sets deleted notes aside, not one that loses them
  ([`a81e0f8`](https://github.com/Toilal/pacenotes/commit/a81e0f89d282a18ba94330fbd620026699b8087a))

- Fork unset no longer fails when another command sets the last fetch aside meanwhile
  ([`4763587`](https://github.com/Toilal/pacenotes/commit/476358741e52bf8851735facc397b51d253d41fd))

- Keep the notes, a fork's configuration and the issues in files whatever git ignores
  ([`a8fcc70`](https://github.com/Toilal/pacenotes/commit/a8fcc7026598c04b60afe58dc9d9452fd1883a20))

- Name AGENTS.md beside CLAUDE.md as the rules in the review briefs
  ([`5cee2ba`](https://github.com/Toilal/pacenotes/commit/5cee2ba981a4834b61da3e92444cbb26d7b41c82))

- No notes are said to come back from a branch set aside that held none
  ([`d5ca943`](https://github.com/Toilal/pacenotes/commit/d5ca943fe743104e0b064d7396d18048df911a91))

- Notes deleted on a fork no longer come back from their last fetch
  ([`efa5697`](https://github.com/Toilal/pacenotes/commit/efa569798b1cd91ed127f1ec71e3cde68ec136b0))

- The configuration of deleted notes is no longer in force after a change
  ([`b199335`](https://github.com/Toilal/pacenotes/commit/b199335340f415727b49296bcffeb4efbd41a7c2))

- The last fetch of deleted notes is dropped once a command
  ([`a26d43f`](https://github.com/Toilal/pacenotes/commit/a26d43f941acf607abb1e80cb79b41dc45509a3d))

- The last fetch of deleted notes is set aside on Windows too
  ([`639ae2f`](https://github.com/Toilal/pacenotes/commit/639ae2faced5c5e442e48ed6ba0766adc2703d7c))

- The preview and merge skills take the main checkout from pacenotes main-checkout
  ([`6865ea4`](https://github.com/Toilal/pacenotes/commit/6865ea489b6a72960e8523c22d39016ce4235824))

- The skills say what main-checkout answers when it refuses
  ([`38e2c03`](https://github.com/Toilal/pacenotes/commit/38e2c03a90f8591103d8988674dccf16f6d7d92b))


## v0.3.0 (2026-12-30)

### Bug Fixes

- Ask for the status block in a fork configured with its notes
  ([`8d3a7f3`](https://github.com/Toilal/pacenotes/commit/8d3a7f3ead09c28a5f5aef58d3d38a80e12a0de1))

- Decision 248 is listed for the skill fork-follow it governs
  ([`97cd78f`](https://github.com/Toilal/pacenotes/commit/97cd78fc2e667ceb88dd1dc46b05e2591edc5635))

- Judge the contribution group as its keys when a file may hide it
  ([`d4e27bb`](https://github.com/Toilal/pacenotes/commit/d4e27bbd1a8caa452f9bbfa2f5303b1ab406c114))

- Name no file that hides a key when the notes have no configuration
  ([`a953f3d`](https://github.com/Toilal/pacenotes/commit/a953f3d1c3782aebeb187579483c442b0d8ea676))

- Refuse host: files in a fork's configuration
  ([`fd70f37`](https://github.com/Toilal/pacenotes/commit/fd70f3744ebd92a79a6571f97588f1e0d840aba2))

- Refuse to read the issues from a folder on another branch
  ([`978aea4`](https://github.com/Toilal/pacenotes/commit/978aea470875c81442aeb254c7f62935b990e45b))

- Refuse to unset a key that does not exist
  ([`6d3bfa4`](https://github.com/Toilal/pacenotes/commit/6d3bfa46db477b5def0e883e19657d0559050ddc))

- Say a push of the notes refused by a branch of the user's own
  ([`4be71ba`](https://github.com/Toilal/pacenotes/commit/4be71ba5dff86afc88d96d98c1135f5be6eb8796))

- Say when the configuration a fork started from still counts
  ([`7541a1a`](https://github.com/Toilal/pacenotes/commit/7541a1ae6667a4ef95a00cb8493816e786340386))

### Features

- Keep a fork's configuration with its notes, on the branch pacenotes
  ([`91f3c62`](https://github.com/Toilal/pacenotes/commit/91f3c62a099030b3c1ee1bc71a1f36d00c56d6c3))

- Keep the issues in files and a fork's notes on one branch, pacenotes
  ([`5afeed4`](https://github.com/Toilal/pacenotes/commit/5afeed4f5283a1d79174d9c4334c46785161c6da))

- Name the skills that only work on a fork fork-integrate and fork-follow
  ([`8177af0`](https://github.com/Toilal/pacenotes/commit/8177af022e9b29fd7006539f983ddc391bad004a))


## v0.2.0 (2026-12-29)

### Bug Fixes

- Ask upstream's own server for a fork on GitHub Enterprise
  ([`b6f0460`](https://github.com/Toilal/pacenotes/commit/b6f046052072a14f21ba678b6fb8c878fde86e76))

- Bring the checkout up to upstream after a merge there
  ([`c170163`](https://github.com/Toilal/pacenotes/commit/c170163c38beddf9dee1795961cd9e914dd3e50b))

- Count open an issue waited on that cannot be read
  ([`0fc35b6`](https://github.com/Toilal/pacenotes/commit/0fc35b6ec7d696f0ec9e71e5c9123868c1e9dc6d))

- Date what is drafted in a review when it is sent
  ([`5544956`](https://github.com/Toilal/pacenotes/commit/5544956667a7556c625b352efb62efecf127d382))

- Do again a merge undone by hand before going on
  ([`eea1bf3`](https://github.com/Toilal/pacenotes/commit/eea1bf35d6aec86cd3dead84f75f7552b13b6f75))

- Drop the ref of a merged branch a single-branch clone does not follow
  ([`d13cb5a`](https://github.com/Toilal/pacenotes/commit/d13cb5a84401cb73860fa9931ffe9e8002cd70b2))

- Find the main checkout of a repository whose git folder is elsewhere
  ([`2d1115d`](https://github.com/Toilal/pacenotes/commit/2d1115da497de986bc40fdccbc224fad305e03f7))

- Finish a merge forced or already made whose review cannot be read
  ([`a201318`](https://github.com/Toilal/pacenotes/commit/a201318a38748b9e41fb369835947dadc4ee64e2))

- Follow upstream's renames to know a commit rebased
  ([`46e1f8d`](https://github.com/Toilal/pacenotes/commit/46e1f8d02b4d665f501feffb17aaeb5b6e267d1d))

- Give a text to gh with its own line ends on Windows
  ([`ec817f4`](https://github.com/Toilal/pacenotes/commit/ec817f449071c77954b7117af1e735d048d26380))

- Give ac's JSON for an issue without criteria once they are turned off
  ([`c077a92`](https://github.com/Toilal/pacenotes/commit/c077a92716c21cc37e9c6e7e056901996e184693))

- Give no pass after a clean review in a checkout left behind
  ([`4498a4a`](https://github.com/Toilal/pacenotes/commit/4498a4acafb805713c4969a0dd97a7ae00fed1e0))

- Give no pass after a clean review once the pull request is merged
  ([`6a45d2c`](https://github.com/Toilal/pacenotes/commit/6a45d2c172de3ee03ddc44c74ebd6e13a575deba))

- Give the pass for the commits made after a clean review
  ([`a12c06b`](https://github.com/Toilal/pacenotes/commit/a12c06b6c90a9d16a49b98f43bcc0aa93df4918c))

- Give the pull request template upstream inherits, and say where its issues' are
  ([`e867345`](https://github.com/Toilal/pacenotes/commit/e867345b3116ea269d8e2a3b2d889cef4381564b))

- Give the reviewer's pass as an extra one after the last allowed
  ([`b2da262`](https://github.com/Toilal/pacenotes/commit/b2da262e3fa41c1fcc5bae7ac9d3db16dc13ba35))

- Give upstream the labels it has of a group further up
  ([`1776273`](https://github.com/Toilal/pacenotes/commit/17762737a7d1371788297cb7c5e340d4719d9d9b))

- Grade the findings of Codex's native review from their priority
  ([`c8059fe`](https://github.com/Toilal/pacenotes/commit/c8059fe4d8fae2903d2098b64c07f7be2e776e0b))

- Have a branch resumed from origin follow origin's
  ([`08d50c3`](https://github.com/Toilal/pacenotes/commit/08d50c384e9f72ec0cf21d076bfa7049673dffb3))

- Have autopilot report someone else's pull request for an issue it runs
  ([`b0a2701`](https://github.com/Toilal/pacenotes/commit/b0a2701c533403a037d283f27efd1bc396ffaf7d))

- Have follow say it is in contribution mode, as its skill reads it
  ([`d6d9385`](https://github.com/Toilal/pacenotes/commit/d6d93854d3a7b6d2df1bd74db01f1505e389e9bb))

- Have the merge skill give the reason of a second refusal
  ([`1cbfbdd`](https://github.com/Toilal/pacenotes/commit/1cbfbdd5a2c6a23961464c2439536a1e5d2abab5))

- Have the merge skill leave a branch behind where no checks run
  ([`8366fea`](https://github.com/Toilal/pacenotes/commit/8366fea58dafeff186e5ae00a729affde187cc6d))

- Have the merge skill update a branch whose checks never start
  ([`3e161b8`](https://github.com/Toilal/pacenotes/commit/3e161b81eb1b58bdab5d7af32b8e4c3eddb8f3e8))

- Have the review skill run the extra pass next: gives
  ([`ed946fa`](https://github.com/Toilal/pacenotes/commit/ed946fa396d2750ba27e60ad02bd997dfe5607d8))

- Hold a pull request that turns off the review its target asks for
  ([`37dc8bb`](https://github.com/Toilal/pacenotes/commit/37dc8bbfb906de4fa9be169bc65fd858cc9c50c5))

- Keep a finished build from being replaced by another session's
  ([`9143c04`](https://github.com/Toilal/pacenotes/commit/9143c044569de710973112571a483c5c4c8d5e30))

- Keep a first decision file out of what is proposed to upstream
  ([`070f01d`](https://github.com/Toilal/pacenotes/commit/070f01d24a4fcf1aa64eda4e375691c6fbaa9092))

- Keep git's own error for a merge preview that is no conflict
  ([`b458948`](https://github.com/Toilal/pacenotes/commit/b458948d9593ec066f7f0d08970332a8a93e4116))

- Keep on --skip what the branch had resolved
  ([`4311836`](https://github.com/Toilal/pacenotes/commit/431183665acc6647d60a64080c1c3ee67cc1a744))

- Keep the fork's configuration on a branch made from upstream
  ([`3bf7913`](https://github.com/Toilal/pacenotes/commit/3bf7913d24507c928ccfb317c1852d74bbee0277))

- Keep the fork's notes and a run's integration branch apart
  ([`6b35da3`](https://github.com/Toilal/pacenotes/commit/6b35da3c93a0a0684a99e1918da3bb14766f61ff))

- Keep what a repository at home sets from a personal null
  ([`091b08e`](https://github.com/Toilal/pacenotes/commit/091b08e5c3bad620709ebf7bd8ecfdd50079e81d))

- Keep what was done by hand in a finished build
  ([`a89c861`](https://github.com/Toilal/pacenotes/commit/a89c8618aa8529df2d5621df1228fea29c238d4b))

- Keep what was resolved in a finished build a new one replaces
  ([`c0f610b`](https://github.com/Toilal/pacenotes/commit/c0f610bbd56e4856744c81aa30e8405457abf9a3))

- Know a commit by its author and date to leave out what brings it
  ([`d07ae20`](https://github.com/Toilal/pacenotes/commit/d07ae205d2fa05b77db735925e958572591778c2))

- Know a repository at home whose git folder is elsewhere
  ([`a7b9bfe`](https://github.com/Toilal/pacenotes/commit/a7b9bfee2aa77855c21e3a2905a4657c7599d68d))

- Know the fork's pull requests after it was renamed
  ([`a60400d`](https://github.com/Toilal/pacenotes/commit/a60400d26dc1d53d81a79dbf93f10d111d47f149))

- Leave out by --skip a merge that git refuses to make again
  ([`4b3aca9`](https://github.com/Toilal/pacenotes/commit/4b3aca935b2a4b408a57f246e0687a130963ca08))

- Leave out what brings the changes of a pull request left out, moved or rebased
  ([`5aa277c`](https://github.com/Toilal/pacenotes/commit/5aa277c50b956e34575c2f2cdabda82cc85b7c35))

- Leave out what is stacked on a pull request left out
  ([`3ed3ee9`](https://github.com/Toilal/pacenotes/commit/3ed3ee9b56d35deac7eb25e177894a96fa753ca6))

- Let a fix on the fork's own branch replace a finished build whatever else moved
  ([`f4661f6`](https://github.com/Toilal/pacenotes/commit/f4661f68778da9c05dd7396aa2cf0b15d5c042f1))

- Let a merge that brings no commit be committed by hand
  ([`aa0a4d7`](https://github.com/Toilal/pacenotes/commit/aa0a4d7f8409ab0f8f0bbef4ebe141ec911f9e66))

- Let a repository rooted at the home folder set its own keys
  ([`f0705ad`](https://github.com/Toilal/pacenotes/commit/f0705adbed05b08cd69f30da72ca804b9d658a5d))

- Let the CLI say that a checkout contributes, for the skills to follow
  ([`1e9aad0`](https://github.com/Toilal/pacenotes/commit/1e9aad026b9a1043fd403f0d6547b160ec9018f1))

- Lose nothing resolved by hand when an integration build is replaced, skipped or continued
  ([`dadf9ac`](https://github.com/Toilal/pacenotes/commit/dadf9ac91773a490f1bb8b78c037fd465467d98c))

- Name every file that still has the decisions line once they are turned off
  ([`4b3d8e2`](https://github.com/Toilal/pacenotes/commit/4b3d8e2895c1cff4abb65e03b296b1ca0cbe80ad))

- Name the checkout on the issue's branch in the review's refusals
  ([`2068343`](https://github.com/Toilal/pacenotes/commit/20683435152d426f1889a292fb752eeffa366844))

- Name the file whose host refuses setup --files in a worktree
  ([`0127686`](https://github.com/Toilal/pacenotes/commit/012768602c08caf45ce4de68cb13f2bb9b2aacc5))

- Name the remote whose tags were not fetched
  ([`2fa53c4`](https://github.com/Toilal/pacenotes/commit/2fa53c410444779f78a9caa7953b4097ad09ebe0))

- Name the reviewer's pass when the branch asks for less than its target
  ([`2b4b249`](https://github.com/Toilal/pacenotes/commit/2b4b2495cbe550b9911181bbf0808e91013fde21))

- Name the user's branch beside someone else's pull request in contribution mode
  ([`bd2f22f`](https://github.com/Toilal/pacenotes/commit/bd2f22fa982c563af432b2db311a45ffca8117b5))

- Never put back from a single-branch clone a commit removed from origin
  ([`0a83538`](https://github.com/Toilal/pacenotes/commit/0a83538a92808cd3cdb55cccef1dc9a766d5bee8))

- Never say a template setup replaces is left as it is
  ([`d93bde8`](https://github.com/Toilal/pacenotes/commit/d93bde868d94151f677c7c62c93c9a9f31270556))

- Pass over a CLAUDE.md only for the AGENTS.md it imports
  ([`d46343d`](https://github.com/Toilal/pacenotes/commit/d46343da99766d40021db234bd53aea43cb1a11e))

- Post no reply on an issue when a pull request was named, nor the reverse
  ([`d2a9235`](https://github.com/Toilal/pacenotes/commit/d2a92353c1911587dda03aee774115d316fc9d97))

- Pull after a merge without writing over an ignored file
  ([`3b4c58e`](https://github.com/Toilal/pacenotes/commit/3b4c58e12e145404c33bb7952c5263f0ebd4b78c))

- Push a pull request's branch again from a single-branch clone
  ([`32bde24`](https://github.com/Toilal/pacenotes/commit/32bde2434f709b0f2cf2f9fbb13abc2147f44f74))

- Push from a single-branch clone once someone else's commits are taken
  ([`917049d`](https://github.com/Toilal/pacenotes/commit/917049d68f10a875bddce062664ab69fe77ad732))

- Put the issue's branch back before resuming a delivery
  ([`4030bb7`](https://github.com/Toilal/pacenotes/commit/4030bb78c39e7b1d7fd2c9ecc3e7fec1bf861b4b))

- Put the status back when a duplicate is not built
  ([`1cea59d`](https://github.com/Toilal/pacenotes/commit/1cea59d7223004dfb78da4f93dab9a3602ec5eea))

- Reach GitHub's API from a remote that uses SSH over the HTTPS port
  ([`789bf79`](https://github.com/Toilal/pacenotes/commit/789bf79977c3bae9a4b243d1b88df27c02019b84))

- Read a CLAUDE.md holding a NUL character without stopping setup
  ([`a294819`](https://github.com/Toilal/pacenotes/commit/a294819026910f4ebbca68cca35f0c05c9d4ec28))

- Read no configuration of the fork from a pull request merged in
  ([`fddda17`](https://github.com/Toilal/pacenotes/commit/fddda172b410a70334e2fe20a62f5eb67788c262))

- Read SSH-only host names as the host they are of
  ([`04909c7`](https://github.com/Toilal/pacenotes/commit/04909c72c32912398d29b2f0bc348252fe16e9c0))

- Read the fork's configuration as its branch has it now
  ([`c8f7315`](https://github.com/Toilal/pacenotes/commit/c8f73157e97c8a19f2100fdd2e6ce10e8794eb4d))

- Read the repository's keys in a worktree whose file links to the home one
  ([`f9b85ec`](https://github.com/Toilal/pacenotes/commit/f9b85ecdc4c22f75d58317280bb115b4182048c3))

- Read whole a commit subject that holds a carriage return
  ([`50ad4db`](https://github.com/Toilal/pacenotes/commit/50ad4dbffc334a047390d76f8483ea066a3386c4))

- Refuse a core.worktree that names a linked worktree
  ([`8ddaf6c`](https://github.com/Toilal/pacenotes/commit/8ddaf6c9b3516699275fa939e1df2a5e7dd7e746))

- Refuse a default branch as the one of the fork's own commits
  ([`48b36bd`](https://github.com/Toilal/pacenotes/commit/48b36bdcd37b669afe569a5df84344156b4a3007))

- Refuse a main checkout that holds none of the files it tracks
  ([`58dbaf0`](https://github.com/Toilal/pacenotes/commit/58dbaf0547447c97bfe087862daa42d61d5b149a))

- Refuse a push over someone else's commits when the clone forces its pushes
  ([`c943a48`](https://github.com/Toilal/pacenotes/commit/c943a48f3e00b88565e429328f07884a595625fd))

- Refuse decisions add's files outside the checkout before looking for one
  ([`cfde949`](https://github.com/Toilal/pacenotes/commit/cfde949c704078e3c64a7aa838f7d0fa5f8e9337))

- Remember that a file git deletes was settled as deleted
  ([`466c411`](https://github.com/Toilal/pacenotes/commit/466c411240d80209fe7ff5260b27627cd75ab216))

- Replay a conflict's resolution from the branch's own merges alone
  ([`3d55801`](https://github.com/Toilal/pacenotes/commit/3d558019f2d39730b054683658d7bc8866b3e831))

- Replay a resolution in a file with CRLF line endings
  ([`8987a7b`](https://github.com/Toilal/pacenotes/commit/8987a7b1e20af4a26154a4122fce0ae0b974b79b))

- Resume a branch in the checkout with all the commits origin has
  ([`634b37c`](https://github.com/Toilal/pacenotes/commit/634b37c0aaf0142d01b2c85d6555f4893823b6a1))

- Resume a branch only origin has in a clone of a single branch
  ([`5821325`](https://github.com/Toilal/pacenotes/commit/5821325835ef43a566c5735fa279d0758bc9b1b8))

- Say a branch that follows none is not pulled after a merge
  ([`365ce4e`](https://github.com/Toilal/pacenotes/commit/365ce4eda35420daac664183088228f3e28cc566))

- Say how to delete the branch when the merge leaves the checkout on it
  ([`b65c00c`](https://github.com/Toilal/pacenotes/commit/b65c00cccf782b391657f748f0d72e41d003d06e))

- Say how to take either version of a text asked again
  ([`fb89083`](https://github.com/Toilal/pacenotes/commit/fb89083663a160f9491d19c0668a41487188ae61))

- Say that a merge was forced past a review that holds it
  ([`b098894`](https://github.com/Toilal/pacenotes/commit/b09889467b340c56de2ab497bae842e0ddd6eb43))

- Say that maintainers are unknown when only review threads wait
  ([`a2a95dc`](https://github.com/Toilal/pacenotes/commit/a2a95dc093f7a98b73f9207069522ce316db8060))

- Say that the line on decisions is to delete once they are turned off
  ([`fbfd516`](https://github.com/Toilal/pacenotes/commit/fbfd5166ae04de95d2958474cfce20a140796bdf))

- Say that who holds the main checkout's issue cannot be told
  ([`59b0816`](https://github.com/Toilal/pacenotes/commit/59b08168587f0956df5b319b10e665bb5785c379))

- See a merge under way in the notes whatever git's version
  ([`556a92a`](https://github.com/Toilal/pacenotes/commit/556a92a3d99b9e60d5ba6e006cf799c3e18e8959))

- See a role on GitLab given by sharing the project with a group
  ([`d25a0ec`](https://github.com/Toilal/pacenotes/commit/d25a0ecd363253bda812cb2097a2ab4cbfe30c84))

- See no change pending in another issue's worktree inside the checkout
  ([`899e250`](https://github.com/Toilal/pacenotes/commit/899e2506ef180b53acb8711eef8e441c43aa1dff))

- See the import of AGENTS.md after a byte order mark
  ([`e355151`](https://github.com/Toilal/pacenotes/commit/e3551519edc981ac5434c13d2cbaeeebb3045a13))

- See the markers of a new conflict in a file resolved before
  ([`b206506`](https://github.com/Toilal/pacenotes/commit/b20650659bfd958987139753dfb5300d37ed1a08))

- Send a reply in a review thread by a file, whatever its length
  ([`f2b05c9`](https://github.com/Toilal/pacenotes/commit/f2b05c98a3201b12cb196913fbb6c7733c60c5e9))

- Show a native finding's one text once
  ([`87f1a83`](https://github.com/Toilal/pacenotes/commit/87f1a834bcc94e293a5e83595b4dd610b60e8eea))

- Show the whole change to read before someone else's code is accepted
  ([`373d093`](https://github.com/Toilal/pacenotes/commit/373d0938ed3d49b2f9c77eadb3492c3cf8723b4d))

- Start no branch in the checkout when its default branch is only guessed
  ([`da2b194`](https://github.com/Toilal/pacenotes/commit/da2b194956bfb681e11e57af6a280b37169e8f64))

- Start the next pass a little before the last one, so nothing falls between
  ([`344d5e5`](https://github.com/Toilal/pacenotes/commit/344d5e544e23d1215cfdcbe573ec60d1cf29b87d))

- Stop at a conflict whatever core.safecrlf says
  ([`b645c1e`](https://github.com/Toilal/pacenotes/commit/b645c1e60aad0bdf68a3dd269d55ca4b8a9a0235))

- Take a skipped pull request's new commits into account
  ([`3cc23ec`](https://github.com/Toilal/pacenotes/commit/3cc23ec6263f2272d882fb00cad44a7772f246a8))

- Take as accepted the very commit that was, and tell apart those written at once
  ([`52ed81f`](https://github.com/Toilal/pacenotes/commit/52ed81f9a60529c2583213af64ec8923baa3fda2))

- Take in a pull request of the user only once each commit is theirs or accepted
  ([`ba9dbae`](https://github.com/Toilal/pacenotes/commit/ba9dbaed6613fd6a2d385bc4fa63fe869a72176a))

- Take no pull request from a fork's default branch as the base of others
  ([`6f16b28`](https://github.com/Toilal/pacenotes/commit/6f16b285f7dee29940b02739db288005df8d7573))

- Take no rebase by someone else for a push of the user
  ([`f4806e8`](https://github.com/Toilal/pacenotes/commit/f4806e81b89acebb80d98c5d01abc5e0f5da877e))

- Take the user's own pull request before another contributor's
  ([`923d7b9`](https://github.com/Toilal/pacenotes/commit/923d7b9fecc1f1fb2d8f684570dc9ceaa2229611))

- Tell a switch done from the branch checked out, not from a hook's failure
  ([`1ecb2f9`](https://github.com/Toilal/pacenotes/commit/1ecb2f9a9e663e09ac57baa6f09447c1dc6b641d))

- Tell a worktree from the main checkout with git before 2.31
  ([`8c6041c`](https://github.com/Toilal/pacenotes/commit/8c6041caa8aaacb77e4579d42e16ece381439a9f))

- Tell an issue built by the user's own pull request in contribution mode
  ([`3ffa9fe`](https://github.com/Toilal/pacenotes/commit/3ffa9fe0a24d17f24819048d8ff81b876e90155e))

- Write a note before upstream takes its part, and leave a merge of the notes alone
  ([`83f576d`](https://github.com/Toilal/pacenotes/commit/83f576d24b53243695ddb328565ca51a736a9f18))

- Write the start-up skill once the checkout is back on the default branch
  ([`1c91d81`](https://github.com/Toilal/pacenotes/commit/1c91d81576387079bad56d2c792b3f36d12bb98a))

### Features

- Build an issue in the checkout, without a worktree, when configured
  ([`6e33be6`](https://github.com/Toilal/pacenotes/commit/6e33be617d1871f428d1b8040e8aab97bf687913))

- Follow what waits on the user upstream and answer it once approved
  ([`26d4d31`](https://github.com/Toilal/pacenotes/commit/26d4d31a96a6fb029deeb2dd5fbd9d54259cac21))

- Group the audit's findings and show them all
  ([`e3d6bf1`](https://github.com/Toilal/pacenotes/commit/e3d6bf169273e73fcaf44db6df561d2432934f5b))

- Keep a fork's integration branch as upstream plus every open pull request
  ([`9715a0a`](https://github.com/Toilal/pacenotes/commit/9715a0a94d3ce9ef5bbfbd6c73fb787ba43cc6a9))

- Keep a fork's notes on a branch of its own, off upstream
  ([`95730c3`](https://github.com/Toilal/pacenotes/commit/95730c3e6d695cf72cd55507d915f3971bec3989))

- Keep the criteria in upstream's issue where the user may edit it
  ([`bc013ee`](https://github.com/Toilal/pacenotes/commit/bc013ee840ba1549723a5e74496bbe4fcab4e796))

- Let a repository merge a branch that is behind its base
  ([`fc9ff86`](https://github.com/Toilal/pacenotes/commit/fc9ff860d0887d88058c9c16abc5d4c6ea9f9667))

- Let a repository turn off acceptance criteria and lighten the review
  ([`aa0250d`](https://github.com/Toilal/pacenotes/commit/aa0250d5c98685e212b5f29324e1d74887c8d314))

- Let a repository turn off the decisions pacenotes keeps
  ([`77f7c4d`](https://github.com/Toilal/pacenotes/commit/77f7c4d6d2b877118f53218957351ecf43a528d7))

- Propose changes to an upstream project from a fork
  ([`c133e19`](https://github.com/Toilal/pacenotes/commit/c133e198fccc9727a8d54e13d12d130e46a7592a))

- Refuse to merge a pull request that was never reviewed
  ([`822e188`](https://github.com/Toilal/pacenotes/commit/822e188c158d084126365c3e06d0bbbbe52a6072))

- Say which labels upstream could have had are kept in the notes
  ([`a900121`](https://github.com/Toilal/pacenotes/commit/a900121572a802d24a08bd381168d6f1fbd0d8c1))

- Write the decisions line in an existing AGENTS.md rather than a new CLAUDE.md
  ([`ffee0c8`](https://github.com/Toilal/pacenotes/commit/ffee0c8ab2ce8fe523c88ee3835c63655d692d4a))

### Performance Improvements

- Answer the hooks without loading the whole CLI
  ([`2a1af9f`](https://github.com/Toilal/pacenotes/commit/2a1af9f5e401a400084b722172a9be02e9d1ccd0))

- Open the transcript only where pacenotes may be set up
  ([`a92214e`](https://github.com/Toilal/pacenotes/commit/a92214e3b8ce0b8275a23b256bb4c58447f53d56))

- Read the status block's labels once a run
  ([`c2849ee`](https://github.com/Toilal/pacenotes/commit/c2849ee7f69ba60e2d7533dba7d47e2ae209d363))


## v0.1.0 (2026-12-20)

- Initial Release
