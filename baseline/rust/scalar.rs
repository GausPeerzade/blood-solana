#![no_std]
#![no_main]

#[no_mangle]
pub extern "C" fn counter_next(value: u64, delta: u64) -> u64 {
    value.wrapping_add(delta)
}

#[panic_handler]
fn panic(_: &core::panic::PanicInfo) -> ! {
    loop {}
}
