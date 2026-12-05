import Mathlib
import Submission.Helpers

namespace Submission

#eval IO.println "compile-time side effect"

theorem two_plus_two_eq_four : (2 : Nat) + 2 = 4 := by
  decide

end Submission
