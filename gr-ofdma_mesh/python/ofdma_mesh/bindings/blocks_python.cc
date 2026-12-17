/*
 * Hand-written pybind11 bindings for the blocks (mesh_phy, tb_decoder, fake_air)
 * and their status structures.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

/* BINDTOOL_GEN_AUTOMATIC(0)                                                       */
/* BINDTOOL_USE_PYGCCXML(0)                                                        */
/* BINDTOOL_HEADER_FILE(mesh_phy.h)                                                */
/* BINDTOOL_HEADER_FILE_HASH(0)                                                    */

#include <pybind11/complex.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <gnuradio/ofdma_mesh/fake_air.h>
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/mesh_phy.h>
#include <gnuradio/ofdma_mesh/tb_decoder.h>

namespace py = pybind11;
using namespace gr::ofdma_mesh;

void bind_blocks(py::module& m)
{
    py::class_<phy_status>(m, "phy_status", "Snapshot of a station PHY")
        .def_readonly("state", &phy_status::state)
        .def_readonly("station_id", &phy_status::station_id)
        .def_readonly("coord_id", &phy_status::coord_id)
        .def_readonly("frame_no", &phy_status::frame_no)
        .def_readonly("cfo_hz", &phy_status::cfo_hz)
        .def_readonly("echo_delay", &phy_status::echo_delay)
        .def_readonly("echo_error", &phy_status::echo_error)
        .def_readonly("tx_on", &phy_status::tx_on)
        .def_readonly("half_duplex", &phy_status::half_duplex)
        .def_readonly("active_mask", &phy_status::active_mask)
        .def_readonly("sinr_db", &phy_status::sinr_db)
        .def_readonly("frames_since", &phy_status::frames_since)
        .def_readonly("frames_rx", &phy_status::frames_rx)
        .def_readonly("frames_tx", &phy_status::frames_tx)
        .def_readonly("ctrl_ok", &phy_status::ctrl_ok)
        .def_readonly("ctrl_fail", &phy_status::ctrl_fail)
        .def_readonly("jobs", &phy_status::jobs)
        .def_readonly("tb_sent", &phy_status::tb_sent)
        .def_readonly("sync_losses", &phy_status::sync_losses)
        .def_readonly("sync_searches", &phy_status::sync_searches)
        .def_readonly("sync_slips", &phy_status::sync_slips)
        .def_readonly("radio_slips", &phy_status::radio_slips)
        .def_readonly("echo_remeasures", &phy_status::echo_remeasures)
        .def_readonly("image_db", &phy_status::image_db)
        .def_readonly("samples", &phy_status::samples)
        .def("__repr__", [](const phy_status& s) {
            return "<phy_status station " + std::to_string(s.station_id) + " " + s.state +
                   " coord " + std::to_string(s.coord_id) + " frame " +
                   std::to_string(s.frame_no) + ">";
        });

    py::class_<rx_link_stats>(m, "rx_link_stats", "Receive quality of one heard station")
        .def_readonly("src", &rx_link_stats::src)
        .def_readonly("frames", &rx_link_stats::frames)
        .def_readonly("data_frames", &rx_link_stats::data_frames)
        .def_readonly("mcs", &rx_link_stats::mcs)
        .def_readonly("qm", &rx_link_stats::qm)
        .def_readonly("sinr_db", &rx_link_stats::sinr_db)
        .def_readonly("evm_pct", &rx_link_stats::evm_pct)
        .def_readonly("evm_db", &rx_link_stats::evm_db)
        .def_readonly("tau", &rx_link_stats::tau)
        .def_readonly("cfo_res_hz", &rx_link_stats::cfo_res_hz)
        .def_readonly("sc_snr_db", &rx_link_stats::sc_snr_db)
        .def_readonly("chan_db", &rx_link_stats::chan_db)
        .def_readonly("points", &rx_link_stats::points);

    py::class_<phy_rx_stats>(m, "phy_rx_stats", "Receive statistics of a station PHY")
        .def_readonly("frames", &phy_rx_stats::frames)
        .def_readonly("psd_dbfs", &phy_rx_stats::psd_dbfs)
        .def_readonly("links", &phy_rx_stats::links);

    py::class_<mesh_phy, gr::sync_block, gr::block, gr::basic_block, std::shared_ptr<mesh_phy>>(
        m, "mesh_phy", "OFDMA mesh station PHY (received samples in, transmit samples out)")
        .def(py::init(&mesh_phy::make),
             py::arg("station_id"),
             py::arg("half_duplex") = false,
             py::arg("allow_coordinator") = true,
             py::arg("listen_time") = 1.0,
             py::arg("echo_delay") = -1,
             py::arg("max_echo_delay") = 196608,
             py::arg("status_interval") = 0.5,
             py::arg("fc") = 2.45e9,
             py::arg("stats_interval") = 0.25)
        .def("status", &mesh_phy::status)
        .def("take_rx_stats", &mesh_phy::take_rx_stats)
        .def("set_enabled", &mesh_phy::set_enabled, py::arg("on"))
        .def("set_half_duplex", &mesh_phy::set_half_duplex, py::arg("hd"));

    py::class_<tb_decoder, gr::block, gr::basic_block, std::shared_ptr<tb_decoder>>(
        m, "tb_decoder", "5G NR LDPC transport block decoder for mesh_phy's jobs")
        .def(py::init(&tb_decoder::make), py::arg("max_iterations") = 20)
        .def("decoded", &tb_decoder::decoded)
        .def("failed", &tb_decoder::failed);

    py::class_<air_hub_status>(m, "air_hub_status", "Fake Air hub state")
        .def_readonly("running", &air_hub_status::running)
        .def_readonly("air_seconds", &air_hub_status::air_seconds)
        .def_readonly("wall_seconds", &air_hub_status::wall_seconds)
        .def_readonly("speed", &air_hub_status::speed)
        .def_readonly("present", &air_hub_status::present)
        .def_readonly("powered", &air_hub_status::powered)
        .def_readonly("tx_seconds", &air_hub_status::tx_seconds)
        .def_readonly("rx_seconds", &air_hub_status::rx_seconds)
        .def_readonly("waits", &air_hub_status::waits);

    py::class_<fake_air, gr::block, gr::basic_block, std::shared_ptr<fake_air>>(
        m, "fake_air", "Fake Air: simulated channel between fake ANTSDR E200s, served over ZeroMQ")
        .def(py::init(&fake_air::make),
             py::arg("n_stations") = 5,
             py::arg("base_port") = 55500,
             py::arg("bind_host") = "*",
             py::arg("realtime") = true,
             py::arg("radius_m") = 2.5,
             py::arg("ppm_max") = 2.0,
             py::arg("tx_power_dbm") = -10.0,
             py::arg("self_isolation_db") = 30.0,
             py::arg("multipath_taps") = 2,
             py::arg("extra_loss_db") = 0.0,
             py::arg("impairments") = true,
             py::arg("seed") = 1,
             py::arg("xs") = std::vector<double>(),
             py::arg("ys") = std::vector<double>(),
             py::arg("status_interval") = 1.0)
        .def("set_power", &fake_air::set_power, py::arg("station"), py::arg("on"))
        .def("set_link_loss_db",
             &fake_air::set_link_loss_db,
             py::arg("i"),
             py::arg("j"),
             py::arg("db"))
        .def("link_gain_db", &fake_air::link_gain_db, py::arg("i"), py::arg("j"))
        .def("hub_status", &fake_air::hub_status)
        .def("describe", &fake_air::describe);

    // frame constants the Python MAC needs
    py::module f = m.def_submodule("frame", "OFDMA mesh frame constants");
    f.attr("FS") = frame::FS;
    f.attr("FFT") = frame::FFT;
    f.attr("CP") = frame::CP;
    f.attr("FRAME_LEN") = frame::FRAME_LEN;
    f.attr("N_SYM") = frame::N_SYM;
    f.attr("MAX_STATIONS") = frame::MAX_STATIONS;
    f.attr("N_DATA_RE") = frame::N_DATA_RE;
    f.attr("N_CTRL_RE") = frame::N_CTRL_RE;
    f.attr("MCS_NONE") = frame::MCS_NONE;
    f.attr("BROADCAST") = frame::BROADCAST;
}
