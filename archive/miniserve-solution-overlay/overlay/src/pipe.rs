//! Define an adapter to implement `std::io::Write` on `Sender<Bytes>`.
use std::io::{self, Error, ErrorKind, Write};

use bytes::{Bytes, BytesMut};
use tokio::sync::mpsc::Sender;

/// Adapter to implement the `std::io::Write` trait on a `Sender<Bytes>` from a tokio channel.
///
/// It uses an intermediate buffer to transfer packets.
pub struct Pipe {
    dest: Sender<io::Result<Bytes>>,
    bytes: BytesMut,
}

impl Pipe {
    /// Wrap the given sender in a `Pipe`.
    pub fn new(destination: Sender<io::Result<Bytes>>) -> Self {
        Pipe {
            dest: destination,
            bytes: BytesMut::new(),
        }
    }
}

impl Write for Pipe {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        // We are given a slice of bytes we do not own, so we must start by copying it.
        self.bytes.extend_from_slice(buf);

        // Then, take the buffer and send it in the channel. `blocking_send` waits for
        // room in the channel, which is what makes a slow client slow the archiver down
        // instead of letting the whole archive pile up in memory. It is only legal
        // outside an async runtime, and archive creation always runs on its own thread.
        self.dest
            .blocking_send(Ok(self.bytes.split().freeze()))
            .map_err(|e| Error::new(ErrorKind::UnexpectedEof, e))?;

        // Return how much we sent - all of it.
        Ok(buf.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
