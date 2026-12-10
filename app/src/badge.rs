//! The tray icon with the count of open "Needs you" items drawn on it. Windows has no tray badge of its own.

/// 5x7 digits, one row per byte, the left pixel in bit 4.
const DIGITS: [[u8; 7]; 10] = [
    [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E],
    [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
    [0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F],
    [0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E],
    [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02],
    [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
    [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E],
    [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
    [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E],
    [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
];
const MARK: [u8; 7] = [0x04, 0x04, 0x04, 0x04, 0x04, 0x00, 0x04]; // "!"
const AMBER: [u8; 4] = [0xF4, 0xAA, 0x5E, 0xFF];
const INK: [u8; 4] = [0x1B, 0x12, 0x05, 0xFF];

use crate::board::Needs;

/// The digits a count shows: two at most, since a third does not fit a tray icon.
pub fn label(count: u32) -> String {
    count.min(99).to_string()
}

/// A copy of the square RGBA `base` with an amber plate in its lower right corner holding the count, or "!" when the
/// list has a mistake and no count can be trusted. The base alone at 0.
pub fn draw(base: &[u8], size: u32, needs: Needs) -> Vec<u8> {
    let mut out = base.to_vec();
    let glyphs: Vec<[u8; 7]> = if needs.broken {
        vec![MARK]
    } else if needs.open == 0 {
        return out;
    } else {
        label(needs.open).bytes().map(|b| DIGITS[usize::from(b - b'0')]).collect()
    };
    let unit = (size / 16).max(1);
    let n = glyphs.len() as u32;
    // A digit is 5 units wide, a gap between two is 1, and the plate keeps 1.5 units around them.
    let pad = unit + unit / 2;
    let width = ((n * 6 - 1) * unit + 2 * pad).min(size);
    let height = (7 * unit + 2 * pad).min(size);
    let (left, top) = (size - width, size - height);
    for y in 0..height {
        for x in 0..width {
            let edge_x = x.min(width - 1 - x);
            let edge_y = y.min(height - 1 - y);
            if edge_x + edge_y < unit {
                continue; // rounded corners
            }
            put(&mut out, size, left + x, top + y, AMBER);
        }
    }
    for (index, glyph) in glyphs.iter().enumerate() {
        let x0 = left + pad + index as u32 * 6 * unit;
        for (row, bits) in glyph.iter().enumerate() {
            for col in 0..5u32 {
                if bits & (0x10 >> col) == 0 {
                    continue;
                }
                for dy in 0..unit {
                    for dx in 0..unit {
                        put(&mut out, size, x0 + col * unit + dx, top + pad + row as u32 * unit + dy, INK);
                    }
                }
            }
        }
    }
    out
}

fn put(pixels: &mut [u8], size: u32, x: u32, y: u32, colour: [u8; 4]) {
    if x < size && y < size {
        let at = ((y * size + x) * 4) as usize;
        pixels[at..at + 4].copy_from_slice(&colour);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn count_of(pixels: &[u8], colour: [u8; 4]) -> usize {
        pixels.chunks(4).filter(|p| *p == colour).count()
    }

    fn open(open: u32) -> Needs {
        Needs { open, broken: false }
    }

    #[test]
    fn nothing_open_leaves_the_icon_alone() {
        let base = vec![7u8; 32 * 32 * 4];
        assert_eq!(draw(&base, 32, open(0)), base);
    }

    #[test]
    fn a_list_with_a_mistake_is_marked_even_when_nothing_is_open() {
        let base = vec![0u8; 32 * 32 * 4];
        let out = draw(&base, 32, Needs { open: 0, broken: true });
        // "!" has 6 lit font pixels, each 2x2 at 32px.
        assert_eq!(count_of(&out, INK), 6 * 4);
        assert_eq!(out, draw(&base, 32, Needs { open: 7, broken: true }));
    }

    #[test]
    fn a_count_is_drawn_in_the_lower_right_and_nowhere_else() {
        let base = vec![0u8; 32 * 32 * 4];
        let out = draw(&base, 32, open(1));
        assert!(count_of(&out, AMBER) > 100);
        // "1" has 10 lit font pixels, each 2x2 at 32px.
        assert_eq!(count_of(&out, INK), 10 * 4);
        // One digit makes a plate 16 wide and 20 high in the lower right corner.
        for (at, pixel) in out.chunks(4).enumerate() {
            if at / 32 < 12 || at % 32 < 16 {
                assert_eq!(pixel, [0, 0, 0, 0], "pixel {at} lies outside the plate");
            }
        }
    }

    #[test]
    fn two_digits_fit_and_more_than_99_reads_99() {
        let base = vec![0u8; 32 * 32 * 4];
        assert_eq!(label(11), "11");
        assert_eq!(draw(&base, 32, open(100)), draw(&base, 32, open(99)));
        assert_eq!(count_of(&draw(&base, 32, open(11)), INK), 2 * 10 * 4);
    }

    /// Writes the icons out to look at: `JOB_HUNT_ICON_DUMP=dir cargo test dump -- --ignored`.
    #[test]
    #[ignore]
    fn dump() {
        let dir = std::env::var("JOB_HUNT_ICON_DUMP").expect("set JOB_HUNT_ICON_DUMP");
        let base = tauri::image::Image::from_bytes(include_bytes!("../icons/32x32.png")).unwrap();
        for count in [0, 3, 11, 48] {
            let path = std::path::Path::new(&dir).join(format!("tray-{count}.rgba"));
            std::fs::write(path, draw(base.rgba(), base.width(), open(count))).unwrap();
        }
    }
}
