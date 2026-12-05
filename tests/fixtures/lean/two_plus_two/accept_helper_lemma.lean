import Mathlib
import Submission.Helpers

namespace Submission

theorem helper : (2 : Nat) + 2 = 2 * 2 := by norm_num

theorem two_plus_two_eq_four : (2 : Nat) + 2 = 4 := by
  rw [helper]

end Submission
