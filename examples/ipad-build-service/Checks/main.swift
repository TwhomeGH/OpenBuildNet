let all = ["App", "Core", "CoreTests"]
let app = ["App", "Core"]
precondition(SelectionCheck.matches(["Core", "App"], expected: app))
precondition(SelectionCheck.matches(["Core", "CoreTests"], expected: ["CoreTests", "Core"]))
precondition(SelectionCheck.matches(["Core", "CoreTests", "App"], expected: all))
precondition(SelectionCheck.matches(["Core", "App", "CoreTests"], expected: all))
for bad in [["App", "Core"], ["Core", "Core", "App"], ["App"], ["Core", "CoreTests"], ["Core", "App", "CoreTests"], []] {
    precondition(!SelectionCheck.matches(bad, expected: app))
}
print("10 selection checks passed")
