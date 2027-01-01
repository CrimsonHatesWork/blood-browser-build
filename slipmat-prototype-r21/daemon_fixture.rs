// SPDX-FileCopyrightText: 2027 Slipmat custom contributors
// SPDX-License-Identifier: GPL-3.0-or-later
//! Explicit local prototype console, deliberately outside account/IPC paths.
use anyhow::{Context,Result,ensure};
use slipmat_core::player::{blood_fixture::BloodFixturePlayer,protocol::Command};
use std::{io::{self,BufRead,Write},path::Path};

pub fn run()->Result<()> {
    let mut args=std::env::args_os().skip(2);
    let browser=args.next().context("provide native Blood browser executable")?;
    let host=args.next().context("provide native media host executable")?;
    ensure!(args.next().is_none(),"expected browser and media host paths");
    let mut player=BloodFixturePlayer::open(Path::new(&browser),Path::new(&host))?;
    let stdout=io::stdout();let mut out=stdout.lock();
    writeln!(out,"{}",player.report()?)?;out.flush()?;
    for line in io::stdin().lock().lines() {
        let line=line?;let mut words=line.split_whitespace();
        let command=match words.next(){
            Some("quit")=>break,
            Some("status")=>None,
            Some("play")=>Some(Command::Play),
            Some("pause")=>Some(Command::Pause),
            Some("toggle")=>Some(Command::PlayPause),
            Some("seek")=>Some(Command::Seek{position_ms:words.next().context("seek requires milliseconds")?.parse()?}),
            _=>anyhow::bail!("expected play, pause, toggle, seek <ms>, status or quit"),
        };
        ensure!(words.next().is_none(),"unexpected argument");
        if let Some(c)=command {player.command(c)?;}
        writeln!(out,"{}",player.report()?)?;out.flush()?;
    }
    Ok(())
}
