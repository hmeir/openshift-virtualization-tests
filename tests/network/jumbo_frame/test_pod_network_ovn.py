"""
VM to VM connectivity over pod network (primary interface) with custom MTU (jumbo frame),
on clusters running OVN Kubernetes CNI.
"""
import pytest

from tests.network.jumbo_frame.utils import (
    assert_jumbo_ping_successful,
    get_destination_ip_address,
)
from tests.network.utils import assert_no_ping


pytestmark = pytest.mark.usefixtures(
    "skip_if_workers_vms",
    "skip_if_not_ovn_cluster",
    "skip_when_no_jumbo_frame_support",
)


class TestJumboPodNetworkOnly:
    @pytest.mark.polarion("CNV-9660")
    def test_jumbo_traffic_over_pod_network_separate_nodes(
        self,
        skip_when_one_node,
        running_vma_jumbo_primary_interface_worker_1,
        running_vmb_jumbo_primary_interface_worker_2,
        cluster_mtu,
    ):
        assert_jumbo_ping_successful(
            destination_vm=running_vmb_jumbo_primary_interface_worker_2,
            source_vm=running_vma_jumbo_primary_interface_worker_1,
            packet_size=cluster_mtu,
        )

    @pytest.mark.polarion("CNV-9671")
    def test_jumbo_traffic_over_pod_network_same_node(
        self,
        running_vma_jumbo_primary_interface_worker_1,
        running_vmc_jumbo_primary_interface_worker_1,
        cluster_mtu,
    ):
        assert_jumbo_ping_successful(
            destination_vm=running_vmc_jumbo_primary_interface_worker_1,
            source_vm=running_vma_jumbo_primary_interface_worker_1,
            packet_size=cluster_mtu,
        )

    @pytest.mark.polarion("CNV-9672")
    def test_jumbo_negative_traffic_over_pod_network_with_oversized_traffic(
        self,
        skip_when_one_node,
        running_vma_jumbo_primary_interface_worker_1,
        running_vmb_jumbo_primary_interface_worker_2,
        cluster_mtu,
    ):
        dst_ip = get_destination_ip_address(
            destination_vm=running_vmb_jumbo_primary_interface_worker_2
        )
        assert_no_ping(
            src_vm=running_vma_jumbo_primary_interface_worker_1,
            dst_ip=dst_ip,
            packet_size=cluster_mtu + 500,
        )


class TestJumboPodNetworkAndSecondary:
    @pytest.mark.polarion("CNV-9663")
    def test_jumbo_traffic_over_pod_network_while_secondary_traffic_flows(
        self,
        skip_if_no_multinic_nodes,
        running_vmd_jumbo_primary_interface_and_secondary_interface,
        running_vme_jumbo_primary_interface_and_secondary_interface,
        cluster_mtu,
        ping_over_secondary,
    ):
        assert_jumbo_ping_successful(
            destination_vm=running_vme_jumbo_primary_interface_and_secondary_interface,
            source_vm=running_vmd_jumbo_primary_interface_and_secondary_interface,
            packet_size=cluster_mtu,
        )
