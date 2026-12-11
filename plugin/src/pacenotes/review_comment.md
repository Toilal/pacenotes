The layout of the review's comment: change it here, `review_comment.py` only fills it in.

A line `%% name` starts a block. `$name` is a value, `$t_name` a word of the issue's
language (`review` in `locales/*.json`), `$$` a dollar sign. A line is left out when one
of its values is empty. `_html` values go where GitHub reads no markdown, in a `summary`.

`marks` gives the emoji of each state, and the kind of the box at the top.

%% marks
critical 🔴
major 🟠
minor 🟡
fixed ✅
settled ⚪
clean TIP
open WARNING
danger CAUTION

%% comment
## 🔍 $t_title

> [!$box]
> **$verdict** · `$head` · $t_passes: $passes · 🔴 $critical · 🟠 $major · 🟡 $minor · ✅ $fixed · ⚪ $others

$open

### $if_settled

$settled

### $t_passes

$panels

%% open
### $mark $id · $criticality · $title

📍 `$where` · $t_pass $number

- 🕰️ $existing
- $reopened
- **$t_problem**: $problem
- **$t_scenario**: $scenario
- **$t_consequence**: $consequence

%% reopened_by
↩️ **$t_pass $number**: $why

%% settled
<details>
<summary>$mark <b>$id</b> · $criticality · $title_html → $outcome</summary>

📍 `$where` · $t_pass $number

- 🕰️ $existing
- **$t_problem**: $problem
- **$t_scenario**: $scenario
- **$t_consequence**: $consequence
- **$t_fix**: $fix
- 🔗 $t_same $same_as
- 🧪 `$test`
- **$t_reason**: $reason

</details>

%% fixed
<a href="$url"><code>$sha</code></a>

%% dismissed
$t_dismissed

%% filed
$t_filed $note

%% skipped
$t_skipped

%% pass
<details>
<summary>
🔁 <b>$t_pass $number</b> · $reviewer
· ✅ $held · ↩️ $reopened
· 🔴 $critical · 🟠 $major · 🟡 $minor
</summary>

🕐 $at UTC · $scope, `$start` → `$end`

**$if_checked**
$checked

**$if_found**
$found

$nothing

</details>

%% held
- ✅ $id: $t_held

%% reopened
- ↩️ $id: $why

%% found
- $mark $id · $title
