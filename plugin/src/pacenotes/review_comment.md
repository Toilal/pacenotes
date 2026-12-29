The layout of the review's comment: change it here, `review_comment.py` only fills it in.

A line `%% name` starts a block. `$name` is a value, `$t_name` a word of the issue's
language (`review` in `locales/*.json`), `$$` a dollar sign. A line is left out when one
of its values is empty.

`marks` gives the emoji of each state, and the kind of the box at the top.

%% marks
critical 🔴
major 🟠
minor 🟡
fixed ✅
settled ⚪
clean TIP
off NOTE
open WARNING
danger CAUTION

%% comment
## 🔍 $t_title

> [!$box]
> **$verdict** · $head · $t_passes: $passes · 🔴 $critical · 🟠 $major · 🟡 $minor · ✅ $fixed · ⚪ $others

$panels

%% pass
$details
<summary>
🔁 <b>$t_pass $number</b> · $reviewer
· ✅ $held · ↩️ $reopened
· 🔴 $critical · 🟠 $major · 🟡 $minor
→ ✅ $fixed · ⚪ $others
</summary>

🕐 $at UTC · $scope, $range

🔎 $t_native: $native · $t_kept: $kept · $t_merged: $merged · $t_dismissed: $ruled_out

**$if_checked**
$checked

$findings

$nothing

**$if_ruled_out**
$ruled_out_list

</details>

%% folded
<details>

%% unfolded
<details open>

%% finding
#### $mark $id · $criticality · $title

📍 $where
$preview

- 🕰️ $existing
- $reopened
- **$t_problem**: $problem
- **$t_scenario**: $scenario
- **$t_consequence**: $consequence
- **$t_fix**: $fix
- 🔗 $t_same $same_as
- 🧪 $test
- ⚪ $closed
- **$t_reason**: $reason

%% reopened_by
↩️ **$t_pass $number**: $why

%% fixed
[`$sha`]($url) $subject

%% dismissed
$t_dismissed

%% filed
$t_filed $note

%% skipped
$t_skipped

%% ruled_out
- ⚪ $what: $reason

%% held
- ✅ $id: $t_held

%% reopened
- ↩️ $id: $why
