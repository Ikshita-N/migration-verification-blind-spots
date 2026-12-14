use std::io::{self, IsTerminal, Write};
use std::net::{IpAddr, SocketAddr, TcpListener};
use std::sync::Arc;
use std::thread;
use std::time::Duration;

use anyhow::Result;
use axum::{
    middleware::{from_fn, from_fn_with_state},
    Router,
};
use clap::{crate_version, CommandFactory, Parser};
use colored::*;
use fast_qr::QRBuilder;
use log::{error, warn};

mod archive;
mod args;
mod auth;
mod compress;
mod config;
mod conn;
mod consts;
mod dispatch;
mod errors;
mod file_op;
mod file_response;
mod file_utils;
mod listing;
mod middleware;
mod pipe;
mod renderer;
mod serve_path;

use crate::config::{MiniserveConfig, MiniserveConfigRef};
use crate::errors::StartupError;

static STYLESHEET: &str = grass::include!("data/style.scss");

/// What every handler is given, and what nothing has to be rebuilt to reach.
#[derive(Clone)]
pub struct AppState {
    pub conf: MiniserveConfigRef,
    /// The compiled stylesheet, including whichever themes were chosen at startup.
    pub stylesheet: Arc<String>,
}

fn main() -> Result<()> {
    let args = args::CliArgs::parse();

    if let Some(shell) = args.print_completions {
        let mut clap_app = args::CliArgs::command();
        let app_name = clap_app.get_name().to_string();
        clap_complete::generate(shell, &mut clap_app, app_name, &mut io::stdout());
        return Ok(());
    }

    if args.print_manpage {
        let clap_app = args::CliArgs::command();
        let man = clap_mangen::Man::new(clap_app);
        man.render(&mut io::stdout())?;
        return Ok(());
    }

    let miniserve_config = MiniserveConfig::try_from_args(args)?;

    run(miniserve_config).map_err(|e| {
        errors::log_error_chain(e.to_string());
        e
    })?;

    Ok(())
}

#[tokio::main(flavor = "multi_thread")]
async fn run(miniserve_config: MiniserveConfig) -> Result<(), StartupError> {
    let log_level = if miniserve_config.verbose {
        simplelog::LevelFilter::Info
    } else {
        simplelog::LevelFilter::Warn
    };

    simplelog::TermLogger::init(
        log_level,
        simplelog::ConfigBuilder::new()
            .set_time_format_rfc2822()
            .build(),
        simplelog::TerminalMode::Mixed,
        if io::stdout().is_terminal() {
            simplelog::ColorChoice::Auto
        } else {
            simplelog::ColorChoice::Never
        },
    )
    .or_else(|_| simplelog::SimpleLogger::init(log_level, simplelog::Config::default()))
    .expect("Couldn't initialize logger");

    if miniserve_config.no_symlinks && miniserve_config.path.is_symlink() {
        return Err(StartupError::NoSymlinksOptionWithSymlinkServePath(
            miniserve_config.path.to_string_lossy().to_string(),
        ));
    }

    let canon_path = miniserve_config
        .path
        .canonicalize()
        .map_err(|e| StartupError::IoError("Failed to resolve path to be served".to_string(), e))?;

    // warn if --index is specified but not found
    if let Some(ref index) = miniserve_config.index {
        if !canon_path.join(index).exists() {
            warn!(
                "The file '{}' provided for option --index could not be found.",
                index.to_string_lossy(),
            );
        }
    }

    let path_string = canon_path.to_string_lossy();

    println!(
        "{name} v{version}",
        name = "miniserve".bold(),
        version = crate_version!()
    );
    if !miniserve_config.path_explicitly_chosen {
        // If the path to serve has NOT been explicitly chosen and if this is NOT an interactive
        // terminal, we should refuse to start for security reasons. This would be the case when
        // running miniserve as a service but forgetting to set the path. This could be pretty
        // dangerous if given with an undesired context path (for instance /root or /).
        if !io::stdout().is_terminal() {
            return Err(StartupError::NoExplicitPathAndNoTerminal);
        }

        warn!("miniserve has been invoked without an explicit path so it will serve the current directory after a short delay.");
        warn!(
            "Invoke with -h|--help to see options or invoke as `miniserve .` to hide this advice."
        );
        print!("Starting server in ");
        io::stdout()
            .flush()
            .map_err(|e| StartupError::IoError("Failed to write data".to_string(), e))?;
        for c in "3… 2… 1… \n".chars() {
            print!("{c}");
            io::stdout()
                .flush()
                .map_err(|e| StartupError::IoError("Failed to write data".to_string(), e))?;
            thread::sleep(Duration::from_millis(500));
        }
    }

    let display_urls = {
        let (mut ifaces, wildcard): (Vec<_>, Vec<_>) = miniserve_config
            .interfaces
            .clone()
            .into_iter()
            .partition(|addr| !addr.is_unspecified());

        // Replace wildcard addresses with local interface addresses
        if !wildcard.is_empty() {
            let all_ipv4 = wildcard.iter().any(|addr| addr.is_ipv4());
            let all_ipv6 = wildcard.iter().any(|addr| addr.is_ipv6());
            ifaces = if_addrs::get_if_addrs()
                .unwrap_or_else(|e| {
                    error!("Failed to get local interface addresses: {}", e);
                    Default::default()
                })
                .into_iter()
                .map(|iface| iface.ip())
                .filter(|ip| (all_ipv4 && ip.is_ipv4()) || (all_ipv6 && ip.is_ipv6()))
                .collect();
            ifaces.sort();
        }

        ifaces
            .into_iter()
            .map(|addr| match addr {
                IpAddr::V4(_) => format!("{}:{}", addr, miniserve_config.port),
                IpAddr::V6(_) => format!("[{}]:{}", addr, miniserve_config.port),
            })
            .map(|addr| match miniserve_config.tls_rustls_config {
                Some(_) => format!("https://{addr}"),
                None => format!("http://{addr}"),
            })
            .map(|url| format!("{}{}", url, miniserve_config.route_prefix))
            .collect::<Vec<_>>()
    };

    let socket_addresses = miniserve_config
        .interfaces
        .iter()
        .map(|&interface| SocketAddr::new(interface, miniserve_config.port))
        .collect::<Vec<_>>();

    let display_sockets = socket_addresses
        .iter()
        .map(|sock| sock.to_string().green().bold().to_string())
        .collect::<Vec<_>>();

    let stylesheet = Arc::new(
        [
            STYLESHEET,
            miniserve_config.default_color_scheme.css(),
            miniserve_config.default_color_scheme_dark.css_dark().as_str(),
        ]
        .join("\n"),
    );

    let conf: MiniserveConfigRef = Arc::new(miniserve_config);
    let app = build_app(AppState {
        conf: conf.clone(),
        stylesheet,
    });

    // Every address is bound before any of them is served, so a port already in use is
    // reported as a refusal to start rather than as a server that half works.
    let listeners = socket_addresses
        .iter()
        .map(|addr| {
            create_tcp_listener(*addr)
                .map_err(|e| StartupError::IoError(format!("Failed to bind server to {addr}"), e))
        })
        .collect::<Result<Vec<_>, _>>()?;

    println!("Bound to {}", display_sockets.join(", "));

    println!("Serving path {}", path_string.yellow().bold());

    println!(
        "Available at (non-exhaustive list):\n    {}\n",
        display_urls
            .iter()
            .map(|url| url.green().bold().to_string())
            .collect::<Vec<_>>()
            .join("\n    "),
    );

    // print QR code to terminal
    if conf.show_qrcode && io::stdout().is_terminal() {
        for url in display_urls
            .iter()
            .filter(|url| !url.contains("//127.0.0.1:") && !url.contains("//[::1]:"))
        {
            match QRBuilder::new(url.clone()).ecl(consts::QR_EC_LEVEL).build() {
                Ok(qr) => {
                    println!("QR code for {}:", url.green().bold());
                    qr.print();
                }
                Err(e) => {
                    error!("Failed to render QR to terminal: {:?}", e);
                }
            };
        }
    }

    if io::stdout().is_terminal() {
        println!("Quit by pressing CTRL-C");
    }

    serve(listeners, app, &conf).await
}

/// Serves `app` on every bound listener until one of them fails.
///
/// The listeners are separate servers sharing one router, which is how a single
/// miniserve answers on both an IPv4 and an IPv6 socket.
async fn serve(
    listeners: Vec<TcpListener>,
    app: Router,
    conf: &MiniserveConfigRef,
) -> Result<(), StartupError> {
    #[cfg(feature = "tls")]
    let tls = conf
        .tls_rustls_config
        .clone()
        .map(|config| axum_server::tls_rustls::RustlsConfig::from_config(Arc::new(config)));

    #[cfg(not(feature = "tls"))]
    let tls: Option<()> = {
        let _ = conf;
        None
    };

    let servers = listeners.into_iter().map(|listener| {
        // Connection info is asked for by name in the listing footer and in the access
        // log, so it has to be put where a handler can find it.
        let service = app.clone().into_make_service_with_connect_info::<SocketAddr>();

        let tls = tls.clone();
        async move {
            match tls {
                #[cfg(feature = "tls")]
                Some(tls) => {
                    axum_server::from_tcp_rustls(listener, tls)
                        .map(conn::Timed)
                        .serve(service)
                        .await
                }
                #[cfg(not(feature = "tls"))]
                Some(()) => unreachable!("TLS is not compiled in"),
                None => {
                    axum_server::from_tcp(listener)
                        .map(conn::Timed)
                        .serve(service)
                        .await
                }
            }
        }
    });

    futures_util::future::try_join_all(servers)
        .await
        .map(|_| ())
        .map_err(|e| StartupError::IoError("".to_owned(), e))
}

/// Allows us to set low-level socket options
///
/// This mainly used to set `set_only_v6` socket option
/// to get a consistent behavior across platforms.
/// see: https://github.com/svenstaro/miniserve/pull/500
fn create_tcp_listener(addr: SocketAddr) -> io::Result<TcpListener> {
    use socket2::{Domain, Protocol, Socket, Type};
    let socket = Socket::new(Domain::for_address(addr), Type::STREAM, Some(Protocol::TCP))?;
    if addr.is_ipv6() {
        socket.set_only_v6(true)?;
    }
    socket.set_reuse_address(true)?;
    socket.bind(&addr.into())?;
    socket.listen(1024 /* Default backlog */)?;
    Ok(TcpListener::from(socket))
}

/// Assembles the one router the server runs.
///
/// Requests pass through the layers in the order they are listed here, which is why
/// they are listed in that order and applied in reverse: what negotiates the encoding
/// has to see the request before what compresses the body, and both have to be able to
/// speak about a response the routes have already produced.
fn build_app(state: AppState) -> Router {
    let conf = state.conf.clone();

    Router::new()
        .fallback(dispatch::dispatch)
        .layer(from_fn_with_state(conf.clone(), auth::handle_auth))
        .layer(from_fn_with_state(
            conf.clone(),
            middleware::default_headers_layer,
        ))
        .layer(from_fn_with_state(conf.clone(), errors::error_page_layer))
        .layer(from_fn(middleware::access_log_layer))
        .layer(from_fn_with_state(conf, compress::negotiate_layer))
        .with_state(state)
}
