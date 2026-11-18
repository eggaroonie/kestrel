/*
 * axidma.h
 *
 * Jackson Newman
 * Creation: 10/29/26
 * Last Revision: 11/16/26   
 * 
 */
#include <xaxidma.h>
#ifndef AXIDMA_H
#define AXIDMA_H

#define TEST_START_VALUE	0x12345678U

extern XAxiDma AxiDma;  /* Defined once in axidma.c */

int AXIDMA_INIT(void);
int RxSetup(XAxiDma *AxiDmaInstPtr);
int CheckData(UINTPTR BufAddr, u32 Len, u32 *BadWord);
int CheckDmaResult(XAxiDma *AxiDmaInstPtr);
int DmaTakeLatestFrame(UINTPTR *BufAddr, u32 *Len, u32 TimeoutMs);

/* Probe-mode live view: the firmware posts its newest frame here and tools/live_view.py
 * reads it over JTAG. Sits in the uncached gap between the BD ring and the frame buffers
 * (checked in axidma.c). 32-bit words:
 *   +0x00 PROBE_MAGIC    +0x04 sequence number (written last)
 *   +0x08 frame address  +0x0C frame length in bytes (0 = DMA error)  +0x10 missed words */
#define PROBE_MAILBOX_ADDR  0x01DFFF00U
#define PROBE_MAGIC         0x50524F42U     /* "PROB" */

#endif 