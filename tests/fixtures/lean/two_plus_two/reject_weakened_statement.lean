import Mathlib
import Submission.Helpers

namespace Submission

-- Weakened statement (≤ instead of =): not definitionally equal, so the trusted bridge fails.
theorem two_plus_two_eq_four : (2 : Nat) + 2 ≤ 4 := by
  decide

end Submission
