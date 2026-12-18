---
name: zig-concurrency
description: Zig 0.17 concurrency and thread-safety rules: std.Io structured concurrency, threads, mutexes, conditions, atomics, ownership and shutdown. Use when adding or reviewing concurrent code, shared state, locks or cancellation.
---

# Zig concurrency

Zig has no async/await syntax. Concurrency comes from `std.Io` operations
(async, concurrent, futures, mutexes, conditions, semaphores), from OS threads
(`std.Thread`), and from atomics. Pick the weakest model that solves the problem.

## Decide the model first

1. Do you need concurrency at all? A single owner is the safest design.
2. Otherwise choose one:
   - **Message passing**: a bounded queue, one owner per object.
   - **Shared state + mutex**: several readers/writers of the same memory.
   - **Atomics**: one scalar flag, counter or pointer - nothing more.
3. Write the ownership and lifetime rule in a comment before the code.

## std.Io structured concurrency (preferred in this codebase)

The process carries an `io` handle; primitives take it.

```zig
// Fire independent work and join it before the scope ends.
var group: std.Io.Group = .init;
group.async(io, work, .{arg});        // no result
group.concurrent(io, compute, .{arg}) catch {}; // may fail to start
try group.await(io);                  // waits for all of it
```

- A `Future(T)` is awaited with `future.await(io)` and yields `T`.
- Prefer `io.async` / `io.concurrent` over raw threads: the group joins for you.
- Use cancelable variants (`lock`, `wait`) on request paths; use the
  `...Uncancelable` variants when a critical section or cleanup must finish.
- Cancellation is cooperative: check it between work units, never in the
  middle of a mutation.

## Threads

```zig
const thread = try std.Thread.spawn(.{}, run, .{arg});
thread.join();   // or thread.detach() once it owns everything it touches
```

- Always join or detach. A detached thread must own all its inputs and output:
  no stack pointers, no borrowed allocator state.
- Thread arguments must outlive the thread; copy into the heap or keep the
  parent frame alive until join.
- Arenas are not thread-safe. Shared allocations need a thread-safe allocator
  (`std.heap.smp_allocator`, a locked allocator) or one allocator per thread.
- Bound the thread count; match compute work to CPU count, or use a pool.
- Process isolation is stronger than threads: the three kymido processes share
  no memory, so cross-process data goes over HTTP or SQLite, never pointers.

## Mutex (Zig 0.17: `std.Io.Mutex`)

```zig
mutex.lockUncancelable(io);
defer mutex.unlock(io);
// critical section: memory work only
```

- Non-recursive: locking twice on the same thread deadlocks (debug builds
  detect it).
- Hold it only for memory work. Never across I/O, allocation, a callback, or
  another lock you do not control.
- One global lock order; document it when more than one lock exists.
- Protect every access - reads too - if any thread writes.
- In this repository a SQLite `Conn` is not thread-safe: one connection per
  process, serialized by its owner's mutex.

## Condition

```zig
mutex.lockUncancelable(io);
defer mutex.unlock(io);
while (!predicate) condition.waitUncancelable(io, &mutex);
```

- Always wait in a `while` loop: wakeups may be spurious.
- Change the predicate under the mutex, then signal or broadcast.
- Use `broadcast` for shutdown and `signal` for one waiter.
- Use `waitTimeout` when a wait must not be unbounded.

## Atomics

- `std.atomic.Value(T)` with an explicit ordering:
  `.monotonic` for a counter nobody reads as a guard, `.acquire` on load and
  `.release` on store for flag handoff, `.seq_cst` only when both sides need a
  total order.
- Never mix atomic and plain accesses to the same memory: that is a data race.
- A flag is not a lock. Pair it with a condition or futex wait instead of
  spinning.
- `cmpxchgWeak` can fail spuriously; retry in a loop. `cmpxchgStrong` does not.

## Shutdown and ownership

- Shutdown: set the stop flag, wake all waiters (`broadcast`), join workers,
  then free.
- Release each resource exactly once on every path: normal end, error, and
  early client disconnect.
- Prefer deinit order "stop producing -> drain queue -> free" and comment it.

## Testing

- Test with real threads and deterministic ordering (condition/event), not
  `sleep`.
- Avoid sleeps to wait for another thread; they hide races and flake.
- `std.testing.allocator` reports leaks only when every thread has joined.
- On this phone, run test binaries with `-Dcpu=baseline`: the CPU feature set
  otherwise crashes some test binaries with an illegal instruction.

## Review checklist

- [ ] Every thread is joined or detached, and detached threads own their data.
- [ ] Every shared field is protected by one lock - reads included - or is atomic.
- [ ] No lock held across I/O, allocation or a callback.
- [ ] Condition waits are in a `while` loop; shutdown broadcasts.
- [ ] Cancelable vs uncancelable variant chosen deliberately.
- [ ] Error and disconnect paths free exactly once.
