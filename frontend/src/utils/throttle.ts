/**
 * `fn` at most once every `ms`: the first call runs at once, and calls during the wait collapse
 * into one more run when it ends. `cancel` drops a pending run (on unmount).
 */
export default function throttle(fn: () => void, ms: number) {
    let timer: ReturnType<typeof setTimeout> | null = null;
    let again = false;
    const run = () => {
        fn();
        timer = setTimeout(() => {
            timer = null;
            if (again) {
                again = false;
                run();
            }
        }, ms);
    };
    const call = () => {
        if (timer) again = true;
        else run();
    };
    call.cancel = () => {
        if (timer) clearTimeout(timer);
        timer = null;
        again = false;
    };
    return call;
}
