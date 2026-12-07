#!/usr/bin/env python3

#
# This file is not part of LiteX.
# Copyright (?) 2025 Sven Krause <sven.krause@fh-dortmund.de> 
#
# SPDX-License-Identifier: BSD-2-Clause

import shutil
import yaml
import sys
import os

from litex.soc.interconnect import *
from litex.soc.interconnect.csr_eventmanager import *
from litex.gen import LiteXModule
from litex.build.generic_platform import * 
#from litex.soc.interconnect import stream
from litex.soc.cores.dma import WishboneDMAReader, WishboneDMAWriter

""" This file contains classes related to DMA for use with litex_generator.py

    NOTE: All of this here is still work in progress and may contain some bad designs!

    This comment is used for general information on what's here as well as how LiteX's
    stream interfaces work. It is supposed to serve as documentation of how this aspect
    of the System Builder works. If you have anything to add or correct, feel free to 
    reach out and submit your notes.    
    
    Some important observations reagrding the stream classes:
        -The "stream" classes are a flexible way to implement dma and other data
         streams and can be adapted to work with different interfaces
        -The standard interface is not very transparent and it's not really obvious how
         signals will behave when they aren't deliberately controlled in the design
            -E.g. signals like "first" and "last" will have to be set somewhere in the
             chain of "Endpoints". If they are not set explicitly, it is assumed that
             they will come form the previous link in the chain. If no link sets the 
             signals, they will always be 0.
        -It seems that there aren't many "hard" rules on how to use the stream classes
         and the "correct" way depends on the application. LiteX will not stop
         you from creating nonsense designs, so that must be taken into account.
    """

####Interface for external DMA streams
#   This is made to match the OpenEye
#   data_width is usually the system bus width
#   _i and _o suffixes are from the pov of OpenEye, NOT SoC! 
def openeye_dma_io(data_width=64):
    return [
        ("openEye", 0,
            Subsignal("clk", Pins(1)),
            Subsignal("rst_n", Pins(1)),
            Subsignal("ready_dma_o", Pins(1)),         #openEye ready to receive data
            Subsignal("data_dma_i", Pins(data_width)), #openEye data_in
            Subsignal("enable_dma_i", Pins(1)),        #openEye data_enable
            Subsignal("ready_dma_i", Pins(1)),      
            Subsignal("data_dma_o", Pins(data_width)),
            Subsignal("enable_dma_o", Pins(1)),
            Subsignal("last_data_o", Pins(1)),
        )
    ]

#Generic Stream interfaces 
#_i and _o suffixes from pov of SoC! 
def generic_dma_stream_io(data_width=32):
    return[
        ("dma_stream_io", 0, 
            Subsignal("clk_o", Pins(1)),
            Subsignal("rst_o", Pins(1)),
            Subsignal("ready_i", Pins(1)),
            Subsignal("valid_o", Pins(1)),
            Subsignal("data_o", Pins(data_width)),
            Subsignal("last_o", Pins(1)),
            Subsignal("ready_o", Pins(1)),
            Subsignal("valid_i", Pins(1)),
            Subsignal("data_i", Pins(data_width)),
            Subsignal("last_i", Pins(1)),
        )
    ]
def generic_dma_stream_o(data_width=32):
    return[
        ("dma_stream_out", 0,
            Subsignal("clk_o", Pins(1)),
            Subsignal("rst_o", Pins(1)),
            Subsignal("ready_i", Pins(1)),
            Subsignal("valid_o", Pins(1)),
            Subsignal("data_o", Pins(data_width)),
            Subsignal("last_o", Pins(1)),
        )
    ]
def generic_dma_stream_i(data_width=32):
    return[
        ("dma_stream_in", 0,
            Subsignal("clk_o", Pins(1)),
            Subsignal("rst_o", Pins(1)),
            Subsignal("ready_o", Pins(1)),
            Subsignal("valid_i", Pins(1)),
            Subsignal("data_i", Pins(data_width)),
            Subsignal("last_i", Pins(1)),
        )
    ]    
#---------------------------------------------------

####Top-Level------------------------------------------------------------------------------
#   These classes can be instantiated directly in the litex_generator.py
#   They instantiate sub-classes defined below or imported from liteX

class GenericWbDma(LiteXModule):
    def __init__(self, soc, name="generic_dma", direction="in+out", dma_width=32, fifo_depth=32):                
        assert direction in ["in","out","in+out"]
        if "in" in direction:
            #set up input interface
            bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",   #address by word, other option is "byte"
                mode = "w", #writes to bus
            )
            #TODO: Figure out how to best handle endianness
            self.dmaWriter = dmaWriter = WishboneDMAWriter(bus=bus, endianness="big", with_csr=True)
            #check whether the SoC has a dedicated dma_bus; if not, use main bus
            dma_bus = getattr(soc, "dma_bus", soc.bus)
            #add bus master 
            dma_bus.add_master(master=bus)
            if not "out" in direction:
                soc.platform.add_extension(generic_dma_stream_i(dma_width))
                io_pads = soc.platform.request("dma_stream_in")
                self.core = core = GenericDMACore(pads=io_pads, bus_width=soc.bus.data_width, dma_width=dma_width, direction=direction) 
                self.comb += core.source.connect(dmaWriter.sink)
        if "out" in direction:
            #set up output interface
            bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",
                mode = "r", #reads from bus
            )
            self.dmaReader = dmaReader = WishboneDMAReader(bus=bus,fifo_depth=fifo_depth, endianness="big", with_csr=True)
            dma_bus = getattr(soc, "dma_bus", soc.bus)
            dma_bus.add_master(master=bus)
            if not "in" in direction:
                soc.platform.add_extension(generic_dma_stream_o(dma_width))
                io_pads = soc.platform.request("dma_stream_out")
                self.core = core = GenericDMACore(pads=io_pads, bus_width=soc.bus.data_width, dma_width=dma_width, direction=direction)
                self.comb += dmaReader.source.connect(core.sink)
        if "in" in direction and "out" in direction:
            #set up input/output interface
            soc.platform.add_extension(generic_dma_stream_io(dma_width))
            io_pads = soc.platform.request("dma_stream_io")
            self.core = core = GenericDMACore(pads=io_pads, bus_width=soc.bus.data_width, dma_width=dma_width, direction=direction)
            self.comb += core.source.connect(dmaWriter.sink)
            self.comb += dmaReader.source.connect(core.sink)

class OpenEyeDmaWb(LiteXModule):
    def __init__(self, soc, name="openeye_dma", dma_width=64, fifo_depth=32):  #FIFO useful? What is efficient size?
        #FIFO depth of 1024 (length of output test stream) may be good for the test...
        io_pads = soc.platform.request("openEye")
        self.core = core = OpenEyeDMACore(pads=io_pads, bus_width=soc.bus.data_width, dma_width=dma_width)
        
        #Setup DMWriter to write to memory
        bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",   #address by word, other option is "byte"
                mode = "w", #writes to bus
        )        
        self.openEye2mem = openEye2mem = WishboneDMAWriter(bus=bus, endianness="big", with_csr=True)
        self.comb += core.source.connect(openEye2mem.sink)
        #check whether the SoC has a dedicated dma_bus; if not, use main bus
        dma_bus = getattr(soc, "dma_bus", soc.bus)
        #add bus master 
        dma_bus.add_master(master=bus)
        
        #Setup DMAReader to read from memory
        bus = wishbone.Interface(
            data_width  = soc.bus.data_width,
            adr_width   = soc.bus.get_address_width(standard="wishbone"),
            adressing   = "word",
            mode = "r", #reads from bus
        )
        self.mem2openEye = mem2openEye = WishboneDMAReader(bus=bus,fifo_depth=fifo_depth, endianness="big", with_csr=True)
        self.comb += mem2openEye.source.connect(core.sink)
        #see above comment on dma_bus
        dma_bus = getattr(soc, "dma_bus", soc.bus)
        dma_bus.add_master(master=bus)
        
        #here comes some eventhandler stuff I do not properly understand yet
        self.ev = ev = EventManager()    #instantiate eventmanager (interrupt handler?) 
        ev.openEye2mem = EventSourcePulse(description="openEye2Mem DMA terminated.")
        ev.mem2openEye = EventSourcePulse(description="Mem2openEye DMA terminated.") 
        
#   These are simple tests and may be useful as examples        
class WishboneDmaTestSimple(LiteXModule):
    def __init__(self, soc, name="generic_dma", mode="read+write", fifo_depth=256):
        #check if directionality mode input is valid
        assert mode in ["read", "write", "read+write"]
        
        #"Core" handles the high-level control and contains the dummy target fifo
        self.core = core = DMATestCore(soc.bus.data_width)
        
        bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",   #address by word, other option is "byte"
                mode = "w", #writes to bus
        )        
        self.x2mem_dma = x2mem_dma = WishboneDMAWriter(bus=bus, endianness=soc.cpu.endianness, with_csr=True)
        self.comb += core.source.connect(x2mem_dma.sink)
        #haven't entirely figured out the significance of this
        dma_bus = getattr(soc, "dma_bus", soc.bus)
        dma_bus.add_master(master=bus)
        bus = wishbone.Interface(
            data_width  = soc.bus.data_width,
            adr_width   = soc.bus.get_address_width(standard="wishbone"),
            adressing   = "word",
            mode = "r", #reads from bus
        )
        self.mem2x_dma = mem2x_dma = WishboneDMAReader(bus=bus,fifo_depth=fifo_depth, endianness=soc.cpu.endianness, with_csr=True)
        self.comb += mem2x_dma.source.connect(core.sink)
        #see above comment on dma_bus
        dma_bus = getattr(soc, "dma_bus" , soc.bus)
        dma_bus.add_master(master=bus)
        
        #here comes some eventhandler stuff I do not properly understand yet
        self.ev = ev = EventManager()    #instantiate eventmanager (interrupt handler?) 
        if "read" in mode:
            ev.x2mem_dma = EventSourcePulse(description="Block2Mem DMA terminated.")
        if "write" in mode:
            ev.mem2x_dma = EventSourcePulse(description="Mem2Block DMA terminated.") 
  
class WishboneDmaTest(LiteXModule):
    def __init__(self, soc, name="generic_dma", mode="read+write", data_width=32, fifo_depth=256):
        #check if directionality mode input is valid
        assert mode in ["read", "write", "read+write"]
        
        #"Core" handles the high-level control and contains the dummy target fifo
        self.core = core = DMATestCore(data_width)
        
        """Initial version modeled after LiteSDCard
           here an interface to the wishbone bus is created for the "read" side
           "read" means read from X, write to Mem
        """
        if "read" in mode:
            bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",   #address by word, other option is "byte"
                mode = "w", #writes to bus
            )
            self.x2mem = x2mem = WishboneDmaXToMem (bus=bus, endianness=soc.cpu.endianness, data_width=data_width)
            self.comb += core.source.connect(x2mem.sink)
            #I'm not entirely sure what the "dma_bus" is about
            dma_bus = getattr(soc, "dma_bus", soc.bus)
            dma_bus.add_master(master=bus)
            
        if "write" in mode:
            bus = wishbone.Interface(
                data_width  = soc.bus.data_width,
                adr_width   = soc.bus.get_address_width(standard="wishbone"),
                adressing   = "word",
                mode = "r", #reads from bus
            )
            self.mem2x = mem2x = WishboneDmaMemToX(bus=bus, endianness=soc.cpu.endianness, data_width=data_width)
            self.comb += mem2x.source.connect(core.sink)
            #see above comment on dma_bus
            dma_bus = getattr(soc, "dma_bus", soc.bus)
            dma_bus.add_master(master=bus)
            
        #here comes some eventhandler stuff I don't really undrstand yet...
        self.ev = ev = EventManager()    #instantiate eventmanager (interrupt handler?) 
        if "read" in mode:
            ev.x2mem_dma = EventSourcePulse(description="Block2Mem DMA terminated.")
        if "write" in mode:
            ev.mem2x_dma = EventSourcePulse(description="Mem2Block DMA terminated.")

####Controls / "Cores"---------------------------------------------------------------------
#   This section contains classes for high-level control of the data flow
#   DMATestCore is part of WishboneDmaTest and WishboneDmaTestSimple
class GenericDMACore(LiteXModule):
    """
    This core is used to create a generic DMA interface between the base SoC and an
    external core with a simple streaming interface using a valid/ready handshake.    
    """
    def __init__(self, pads, bus_width, dma_width, direction="in+out"):
        data_out    = Signal(dma_width)
        read_valid      = Signal()  #connects to "valid_i"
        read_ready      = Signal()  #connects to "ready_o"
        
        data_in     = Signal(dma_width)
        write_ready     = Signal()  #connects to "ready_i"
        write_valid     = Signal()  #connects to "valid_o"
        last_data_in    = Signal()  #connects to "last_data"
        
        #These signals decouple the CSR from the FSM 
        _read = Signal()
        _write = Signal()

        #Converter to allow bus_width and dma_width to be different
        converter_in = stream.Converter(dma_width, bus_width, reverse = False)
        converter_out = stream.Converter(bus_width, dma_width, reverse = False)
        
        assert direction in ["in","out","in+out"]
        if "in" in direction:         
            self.source =   stream.Endpoint([("data", bus_width)]) #output to DMAWriter
            #Converter to allow bus_width and dma_width to be different
            converter_in = stream.Converter(dma_width, bus_width, reverse = False)
            self.submodules += converter_in
            self.write      = CSRStorage(description="Write data to memory")
            #Connect incoming converter dma_width->bus_width
            self.comb += converter_in.source.connect(self.source)
            self.comb += pads.ready_o.eq(write_ready)
            self.comb += data_in.eq(pads.data_i)
            self.comb += write_valid.eq(pads.valid_i)
            self.comb += last_data_in.eq(pads.last_i)
            self.comb += _write.eq(self.write.storage)
            
        if "out" in direction:
            self.sink   =   stream.Endpoint([("data", bus_width)]) #input from DMAReader
            self.submodules += converter_out
            self.read       = CSRStorage(description="Read data from memory")
            #Connect outgoing converter bus_width->dma_width
            self.comb += self.sink.connect(converter_out.sink)
            self.comb += pads.data_o.eq(data_out)
            self.comb += read_ready.eq(pads.ready_i) #this is for writing to openeye
            self.comb += pads.valid_o.eq(read_valid)
            self.comb += pads.last_o.eq(converter_out.sink.last)
            self.comb += _read.eq(self.read.storage)
           
        #base address and length of transmission are given to DMAReader's/Writer's CSRs
        self.start      = CSRStorage(description="Start transmission of data")
        self.busy       = CSRStatus(description="Indicates if transaction is ongoing")
        #'start' variable reacts to writes to self.start, creating a starting pulse
        start           = self.start.re 

####Here the top module "pads" are connected to the "stream" interface via intermediate signals 
        self.comb += pads.clk_o.eq(ClockSignal("sys"));

        self.fsm = fsm = FSM()
        fsm.act("IDLE",
            #Disconnect the signals for data and handshakes
            read_valid.eq(0),
            data_out.eq(0),
            converter_out.source.ready.eq(0),
            converter_in.sink.valid.eq(0),
            converter_in.sink.data.eq(0),
            write_ready.eq(0),
            #Set busy status to 0 
            NextValue(self.busy.status, 0),
            If(start,
                If(_read,
                    NextValue(self.busy.status, 1),
                    NextState("DATA-READ")
                ).Elif(_write,
                    NextValue(self.busy.status, 1),
                    NextState("DATA-WRITE")
                )
            )
        )
        fsm.act("DATA-READ",
            #connect DMAReader to OpenEye
            read_valid.eq(converter_out.source.valid),
            data_out.eq(converter_out.source.data),
            converter_out.source.ready.eq(read_ready),            
            
            If((converter_out.source.last & converter_out.source.ready & converter_out.source.valid),
                
                If(_write,
                    NextState("DATA-WRITE")
                ).Else(
                    NextValue(self.busy.status, 0),
                    NextState("IDLE")
                )
            )
        )
        
        fsm.act("DATA-WRITE",
            write_ready.eq(converter_in.sink.ready),
            converter_in.sink.valid.eq(write_valid),         
            converter_in.sink.data.eq(data_in),
            
            If((last_data_in & write_ready & write_valid), 
                NextValue(self.busy.status, 0),
                NextState("IDLE")
            )
        )
        
class OpenEyeDMACore(LiteXModule):
    """
    This core is used to create a DMA interface between the SoC and the
    OpenEye scalable DNN-accelerator. It is controlled via CSR registers.
    The FSM reacts to the self.start.re register that ceates a pulse whenever
    self.start is written to, so writing anything to the register triggers the FSM.
    The operation is controlled via the self.read and self.write registers.
    If either self.read or self.write are set when the start pulse arrives, the 
    core will attempt to communicate with the OpenEye.
    The core can be used to do individual read/write operations, or do read and
    write consecutively with a single starting pulse for a "fire and forget" type
    of operation.         
    """
    def __init__(self, pads, bus_width, dma_width):
        #These are sink and source with respect to the DMAReader and DMAWriter 
        self.sink   =   stream.Endpoint([("data", bus_width)]) #input from DMAReader 
        self.source =   stream.Endpoint([("data", bus_width)]) #output to DMAWriter
       
        #Control signals from/to CPU
        #base address and length of transmission are given to DMAReader's/Writer's CSRs
        self.start      = CSRStorage(description="Start transmission of data to OpenEye")
        self.read       = CSRStorage(description="Read data from memory; send to OpenEye")
        self.write      = CSRStorage(description="Write data from OpenEye to memory")
        self.reset_n    = CSRStorage(description="Reset signal for OpenEye")
        self.sending    = CSRStatus(description="Indicates to CPU that data is being sent")
        self.receiving  = CSRStatus(description="Indicates to CPU that data is being received")
        self.busy       = CSRStatus(description="Indicates if transaction is ongoing")
 
 ####Here the top module "pads" are connected to the "stream" interface via intermediate signals
        #Note: Convention for DMA used, so read/write refers to RAM side 
        data_out        = Signal(dma_width)
        data_in         = Signal(dma_width)
        
        read_valid      = Signal()  #connects to "enable_dma_i" at openEye
        write_ready     = Signal()  #connects to "ready_dma_i"  at openEye
        write_valid     = Signal()  #connects to "enable_dma_o" at openEye 
        read_ready      = Signal()  #connects to "ready_dma_o" at openEye
        last_data_in    = Signal()  #connects to "last_data_o" at openEye
        
        #Converter to allow bus_width and dma_width to be different
        converter_out = stream.Converter(bus_width, dma_width, reverse = False)
        converter_in = stream.Converter(dma_width, bus_width, reverse = False)
        self.submodules += converter_in, converter_out
        
        #Connection outgoing converter bus_width->dma_width
        self.comb += self.sink.connect(converter_out.sink)
        #Connection incoming converter dma_width->bus_width
        self.comb += converter_in.source.connect(self.source)
        
        #Outgoing signals
        self.comb += pads.clk.eq(ClockSignal("sys"))
        self.comb += pads.rst_n.eq(self.reset_n.storage)
        self.comb += pads.data_dma_i.eq(data_out)
        self.comb += pads.ready_dma_i.eq(write_ready) #this is for reading from openeye
        self.comb += pads.enable_dma_i.eq(read_valid)
        
        #Incoming signals
        self.comb += data_in.eq(pads.data_dma_o)
        self.comb += read_ready.eq(pads.ready_dma_o) #this is for writing to openeye
        self.comb += write_valid.eq(pads.enable_dma_o)
        self.comb += last_data_in.eq(pads.last_data_o)
        
        start           = self.start.re
                
        self.fsm = fsm = FSM()
        fsm.act("IDLE",
            #Disconnect the signals for data and handshakes
            read_valid.eq(0),
            data_out.eq(0),
            converter_out.source.ready.eq(0),
            converter_in.sink.valid.eq(0),
            converter_in.sink.data.eq(0),
            write_ready.eq(0),
            #Set all status signals to 0
            NextValue(self.sending.status, 0),
            NextValue(self.receiving.status, 0),
            NextValue(self.busy.status, 0),
            If(start,
                If(self.read.storage,
                    NextValue(self.sending.status, 1),
                    NextValue(self.busy.status, 1),
                    NextState("DATA-READ")
                ).Elif(self.write.storage,
                    NextValue(self.receiving.status, 1),
                    NextValue(self.busy.status, 1),
                    NextState("DATA-WRITE")
                )
            )
        )
        fsm.act("DATA-READ",
            #connect DMAReader to OpenEye
            read_valid.eq(converter_out.source.valid),
            data_out.eq(converter_out.source.data),
            converter_out.source.ready.eq(read_ready),            
            
            If((converter_out.source.last & converter_out.source.ready & converter_out.source.valid),
                NextValue(self.sending.status, 0),
                If(self.write.storage,
                    NextState("DATA-WRITE")
                ).Else(
                    NextValue(self.busy.status, 0),
                    NextState("IDLE")
                )
            )
        )
        
        fsm.act("DATA-WRITE",
            write_ready.eq(converter_in.sink.ready),
            converter_in.sink.valid.eq(write_valid),         
            converter_in.sink.data.eq(data_in),
            
            If((last_data_in & write_ready & write_valid),
                NextValue(self.receiving.status, 0), 
                NextValue(self.busy.status, 0),
                NextState("IDLE")
            )
        )
                
 
class DMATestCore(LiteXModule):    
    from litex.soc.interconnect import stream
    def __init__(self, data_width):
        self.sink   = stream.Endpoint([("data", data_width)])
        self.source   = stream.Endpoint([("data", data_width)])
        #This is the "high level" control logic
        self.start      = CSRStorage(description="Run the test")
        self.wr_done    = CSRStatus(description="Writing complete")
        self.rd_done    = CSRStatus(description="Reading complete")
        
        #some additional CSRs for debugging and understanding what's going on
        self.state = CSRStatus(size=3, description="Current State")
        self.count = CSRStatus(size=8, description="Counter for data read and stuff")
        
         #set up fifo to temporarily store values
        self.fifo = fifo = stream.SyncFIFO([("data", data_width)], 512, buffered = True)
        
        #Like most of this, this is based on the LiteSDCard construct
        #I think this is just assigning variables for cleaner code?
        #maybe the methods from Migen need it idk
        start = self.start.re   #this way the signal should be usable as a "pulse"
        wr_done = self.wr_done.status
        rd_done = self.rd_done.status
    
        data_count = Signal(8)  #8-bit count should be enough
        
        #in analogy to the block delimiter in SDCore, limit data to 32 words
        """
        When using the "last" signals for flow control, this setup wiht the counter
        imposes a hard limit on the length of transmissions. Set up the way it is
        any transmission will be stopped after 32 words.
        """
        self.sync += [
            If(self.sink.valid & self.sink.ready, #under this condition,   
                data_count.eq(data_count + 1),    #a word will be transmitted with each clock cycle 
                If(self.sink.last, data_count.eq(0)) #reset counter on transmission of last word
            )
        ]
        self.comb += If(data_count == 31, 
            self.sink.last.eq(1) #set sink.last, when 31 of 32 words sent
            ).Elif(data_count == 0,
                self.sink.first.eq(1)   #set sink.first for reception of first data
            )
       
        """This implementation also works
        By decoupling the "source.ready" signal from the chain of stream Endpoints
        it can be controlled by the state-machine here and not just by the somewhat
        obscure start and end points of the chain.
        """
        source_ready = Signal()
        self.comb += self.sink.connect(fifo.sink)
        self.comb += fifo.source.connect(self.source, omit={"ready"})
        self.comb += fifo.source.ready.eq(source_ready)
    
        #Control FSM
        self.fsm = fsm = FSM()
        fsm.act("IDLE",
            #initial setup
            NextValue(wr_done, 0),
            NextValue(rd_done, 0),
            NextValue(data_count, 0),
            NextValue(self.state.status, 0),
            
            #Little test here!
            NextValue(source_ready, 0),
            
            If(start,
                NextValue(wr_done, 0),
                NextValue(rd_done, 0),
                NextState("DATA-WRITE")
            )
        )
        fsm.act("DATA-WRITE",
            #self.sink.connect(fifo.sink),
            NextValue(self.state.status, 1),
            If(fifo.sink.valid & fifo.sink.ready & fifo.sink.last,
                #When last word is sent, set wr_done and go to next state
                NextValue(wr_done, 1),
                NextState("WAIT")  
            )
        )
        fsm.act("WAIT",
            NextValue(self.state.status, 2),
            If(start,
                NextState("DATA-READ")
            )
        )
        fsm.act("DATA-READ",
            NextValue(self.state.status, 3),
            #fifo.source.connect(self.source), removed as part of test (see below)
            NextValue(source_ready, self.source.ready),
            If(fifo.source.last & fifo.source.ready,
               #fifo.source.connect(self.source),
               NextValue(source_ready, 0),
               NextValue(self.state.status, 4),                
               NextValue(rd_done, 1),   #on last word, set rd_done
               NextState("IDLE")       #and proceed to IDLE state
            )
        )
        
        
 ####Sub-Classes-----------------------------------------------------------------------------
#   These classes are meant to be used with a wrapper (see WishboneDmaTest)
#   They contain additional adjustable FIFOs and data width converters
#   WishboneDmaXToMem, WishboneDmaMemToX modeled after LiteSDCard's block2mem, mem2block
 
class WishboneDmaMemToX(LiteXModule):
    
    def __init__(self, bus, endianness, fifo_depth=32, data_width=8):
        self.bus = bus
        self.source = stream.Endpoint([("data", data_width)]) #I think "data" is endpoint name, 8 is data width?
        self.irq = Signal() #maybe this exercise can also teach me a thing or two about interrupts in liteX
     
        #initialize dma reader module
        self.dma = WishboneDMAReader(bus, fifo_depth=16, with_csr=True, endianness=endianness)
        #the converter handles the transition from bus_width to data_width
        converter = stream.Converter(bus.data_width, data_width, reverse = True)
        fifo = stream.SyncFIFO([("data", data_width)], fifo_depth, buffered=True)
        self.submodules += converter, fifo
        
        #here some wiring stuff
        #this uses the "stream" classes of litex. 
        #I still haven't quite wrapped my head around how the source/sink terminology works
        self.comb+= [
            self.dma.source.connect(converter.sink),
            converter.source.connect(fifo.sink),
            fifo.source.connect(self.source),
        ]
        
        #This &s previous value of dma._done csr with current one
        #This way the rising edge is detected
        done_d = Signal()
        self.sync += done_d.eq(self.dma._done.status)   #I think the signal is tied to the CSR here
        self.sync += self.irq.eq(self.dma._done.status & ~done_d)

class WishboneDmaXToMem(LiteXModule):
    
    def __init__(self, bus, endianness, fifo_depth=512, data_width=8):
        self.bus = bus
        self.sink = stream.Endpoint([("data", data_width)]) 
        self.irq = Signal()
        
        fifo = stream.SyncFIFO([("data", data_width)], fifo_depth, buffered = True)
        converter = stream.Converter(data_width, bus.data_width, reverse=True)
        self.submodules += fifo, converter
        self.dma = WishboneDMAWriter(bus, endianness=endianness, with_csr=True)
        
        #here Signals are defined and tied to the endpoint and dma classes
        start = Signal()
        connect= Signal()
        #"start" is set to be valid&&first signals from sink (stream.Endoint())
        self.comb += start.eq(self.sink.valid & self.sink.first)
        #"connect" is set 1 when dma._enable.storage (CSR) && start
        #only reset to 0 if dma._enable.storage goes 0
        self.sync += [
            If(~self.dma._enable.storage,
                connect.eq(0)
            ).Elif(start, 
                connect.eq(1)
            )
        ]
        #Here the stream Endpoint "sink" is connected to fifo.sink if
        #dma._enable.storage AND (start OR connect) are set
        #Otherwise the Endpoints "ready" signal is set to 1
        self.comb += [
            If(self.dma._enable.storage & (start | connect),
                self.sink.connect(fifo.sink)
            ).Else(
                self.sink.ready.eq(1)
            ),
            #FIFO gives input to converter, converter gives input to dma
            fifo.source.connect(converter.sink),
            converter.source.connect(self.dma.sink),
        ]
        
        # IRQ / Generate IRQ on DMA done rising edge
        done_d = Signal()
        self.sync += done_d.eq(self.dma._done.status)
        self.sync += self.irq.eq(self.dma._done.status & ~done_d)
 
