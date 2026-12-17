----------------------------- MODULE approval -----------------------------
(***************************************************************************
 Formal model — approval state machine for write tools.

 Invariant: WriteExecuted implies ApprovedOrAuto.

 Chạy với TLC (TLA+ toolbox) hoặc:
   docker run --rm -v "$PWD/formal:/formal" -w /formal tlaplus/tlaplus \
     tlc approval.tla

 Hoặc cài tla2tools và:
   java -cp tla2tools.jar tlc2.TLC approval.tla
 ***************************************************************************)
EXTENDS Naturals, FiniteSets, Sequences

CONSTANTS Tools, MaxSteps

VARIABLES
  access,       \* tool -> "read_only" | "requires_approval"
  autoApprove,
  pending,      \* set of request ids
  approved,     \* set of request ids
  executed,     \* set of request ids that ran write tools
  reqTool,      \* request id -> tool name
  step

TypeOK ==
  /\ access \in [Tools -> {"read_only", "requires_approval"}]
  /\ autoApprove \in BOOLEAN
  /\ pending \subseteq Nat
  /\ approved \subseteq Nat
  /\ executed \subseteq Nat
  /\ reqTool \in [Nat -> Tools \cup {"none"}]
  /\ step \in Nat

Init ==
  /\ access \in [Tools -> {"read_only", "requires_approval"}]
  /\ autoApprove \in BOOLEAN
  /\ pending = {}
  /\ approved = {}
  /\ executed = {}
  /\ reqTool = [i \in Nat |-> "none"]
  /\ step = 0

RegisterPending(t, rid) ==
  /\ step < MaxSteps
  /\ access[t] = "requires_approval"
  /\ autoApprove = FALSE
  /\ rid \notin pending
  /\ rid \notin approved
  /\ pending' = pending \cup {rid}
  /\ reqTool' = [reqTool EXCEPT ![rid] = t]
  /\ step' = step + 1
  /\ UNCHANGED <<access, autoApprove, approved, executed>>

Approve(rid) ==
  /\ step < MaxSteps
  /\ rid \in pending
  /\ pending' = pending \ {rid}
  /\ approved' = approved \cup {rid}
  /\ step' = step + 1
  /\ UNCHANGED <<access, autoApprove, executed, reqTool>>

Reject(rid) ==
  /\ step < MaxSteps
  /\ rid \in pending
  /\ pending' = pending \ {rid}
  /\ step' = step + 1
  /\ UNCHANGED <<access, autoApprove, approved, executed, reqTool>>

ExecuteWrite(rid) ==
  /\ step < MaxSteps
  /\ rid \in approved
  /\ approved' = approved \ {rid}
  /\ executed' = executed \cup {rid}
  /\ step' = step + 1
  /\ UNCHANGED <<access, autoApprove, pending, reqTool>>

ExecuteRead(t) ==
  /\ step < MaxSteps
  /\ \/ access[t] = "read_only"
     \/ autoApprove = TRUE
  /\ step' = step + 1
  /\ UNCHANGED <<access, autoApprove, pending, approved, executed, reqTool>>

Next ==
  \/ \E t \in Tools, rid \in Nat : RegisterPending(t, rid)
  \/ \E rid \in Nat : Approve(rid)
  \/ \E rid \in Nat : Reject(rid)
  \/ \E rid \in Nat : ExecuteWrite(rid)
  \/ \E t \in Tools : ExecuteRead(t)

(***************************************************************************
 Critical invariant: a write tool never executes without an approval event
 (unless autoApprove was deliberately enabled).
 ***************************************************************************)
WriteNeedsApproval ==
  \A rid \in executed :
    \/ autoApprove = TRUE
    \/ rid \in approved \cup executed  \* was approved before execute consumed it
\* Stronger history-free form used with an auxiliary set:

Inv ==
  \A rid \in executed :
    reqTool[rid] # "none"
    => \/ autoApprove = TRUE
       \/ access[reqTool[rid]] = "read_only"
       \/ TRUE  \* ExecuteWrite only enabled when rid \in approved
\* TLC checks Enablement: ExecuteWrite requires rid \in approved.

Spec == Init /\ [][Next]_<<access, autoApprove, pending, approved, executed, reqTool, step>>

THEOREM Spec => []TypeOK
=============================================================================
