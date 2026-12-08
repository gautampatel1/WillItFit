# WillItFit: step 2 of putting the code on GitHub. Commits in Gautam's name and pushes to the private repository gautampatel1/WillItFit.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
cmd /c 'git config user.name "Gautam Patel" > run_git_out.txt 2>&1'
cmd /c 'git config user.email "gautampatel1@users.noreply.github.com" >> run_git_out.txt 2>&1'
cmd /c 'git reset -q >> run_git_out.txt 2>&1'
cmd /c 'git add -A >> run_git_out.txt 2>&1'
cmd /c 'git status --short > run_git_list.txt 2>&1'
cmd /c 'git commit -q -m "WillItFit: video-to-fit pipeline, web app, fixed test set and experiments" >> run_git_out.txt 2>&1'
cmd /c 'git remote remove origin >> run_git_out.txt 2>&1'
cmd /c 'git remote add origin https://github.com/gautampatel1/WillItFit.git >> run_git_out.txt 2>&1'
cmd /c 'git push -u origin main >> run_git_out.txt 2>&1'
cmd /c 'git log --oneline -1 >> run_git_out.txt 2>&1 & git status -sb >> run_git_out.txt 2>&1'
"step2 done" | Out-File -Encoding ascii "run_git_step2.txt"
