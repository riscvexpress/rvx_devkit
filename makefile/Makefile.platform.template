## ****************************************************************************
## ****************************************************************************
## Copyright SoC Design Research Group, All rights reserved.    
## Electronics and Telecommunications Research Institute (ETRI)
##
## THESE DOCUMENTS CONTAIN CONFIDENTIAL INFORMATION AND KNOWLEDGE 
## WHICH IS THE PROPERTY OF ETRI. NO PART OF THIS PUBLICATION IS 
## TO BE USED FOR ANY OTHER PURPOSE, AND THESE ARE NOT TO BE 
## REPRODUCED, COPIED, DISCLOSED, TRANSMITTED, STORED IN A RETRIEVAL 
## SYSTEM OR TRANSLATED INTO ANY OTHER HUMAN OR COMPUTER LANGUAGE, 
## IN ANY FORM, BY ANY MEANS, IN WHOLE OR IN PART, WITHOUT THE 
## COMPLETE PRIOR WRITTEN PERMISSION OF ETRI.
## ****************************************************************************
## 2019-04-15
## Kyuseung Han (han@etri.re.kr)
## ****************************************************************************
## ****************************************************************************

include ${RVX_RELEASE_HOME}/rvx_config_path.mh

TEMPLATE_FILE = ${RVX_DEVKIT_HOME}/makefile/Makefile.platform.template
include ${RVX_UTIL_HOME}/template_makefile.mh

PLATFORM_DIR = ${CURDIR}
PLATFORM_NAME = $(notdir ${PLATFORM_DIR})
RVX_WORKSPACE = $(abspath ${PLATFORM_DIR}/..)

USER_DIR = ./user

APP_DIR = ./app

SIM_RTL_DIRNAME = sim_rtl
SIM_RTL_DIR = ${CURDIR}/${SIM_RTL_DIRNAME}

PLATFORM_XML_FILE=${PLATFORM_DIR}/${PLATFORM_NAME}.xml

ifndef TARGET_IMP_CLASS
ifdef FPGA_NAME
	TARGET_IMP_CLASS = ${FPGA_NAME}
endif
endif

ifndef TARGET_IMP_CLASS
ifdef DEFAULT_FPGA_NAME
	TARGET_IMP_CLASS = ${DEFAULT_FPGA_NAME}
endif
endif

ENGINE_WS=${PLATFORM_DIR}/..
ENGINE_TARGET=platform
ENGINE_USER_CMD_LIST=clean syn sim_rtl imp_fpga clean_imp clean_all_imp app_list fpga_list
ENGINE_USER_CMD_ADV_LIST=user util freeze unfreeze
ENGINE_SYSTEM_CMD_LIST=testbench app_base system_app distclean syn_arch sim_rtl_syn imp_fpga_dir imp_chip
ENGINE_PARA= -p ${PLATFORM_NAME}
ifdef TARGET_IMP_CLASS
ENGINE_PARA+= -tic ${TARGET_IMP_CLASS}
endif

ifndef IMP_INSTANCE_DIR
ifdef IMP_INSTANCE_NAME
	IMP_INSTANCE_DIR = ${PLATFORM_DIR}/${IMP_INSTANCE_NAME}
endif
endif

ifdef IMP_INSTANCE_DIR
ENGINE_PARA+= -imp_dir ${IMP_INSTANCE_DIR}
endif

MAKEFILE_USER_CMD_LIST=test verify edit_xml
MAKEFILE_USER_CMD_ADV_LIST=
include ${RVX_DEVKIT_HOME}/engine/rvx_make2engine.mh

TEST_APP_NAME ?= hello
VERIFY_APP_NAME ?= ${TEST_APP_NAME}

-include ${RVX_DEVKIT_HOME}/makefile/platform.mh

########
# fpga #
########

FPGA_LIST := $(shell ${PYTHON3_CMD} ${RVX_DEVKIT_HOME}/engine/rvx_unified_engine.py -ws ${ENGINE_WS} -cmd platform.fpga_list -p ${PLATFORM_NAME} -log ${ENGINE_LOG_DIR} 2>/dev/null)

${FPGA_LIST}:
	@make imp_fpga TARGET_IMP_CLASS=$@

fpga: imp_fpga

########
# chip #
########

CHIP_LIST = $(notdir $(patsubst %/,%,$(wildcard ${ENGINE_WS}/../hwlib_chip/*/)))

${CHIP_LIST}:
	@make imp_chip TARGET_IMP_CLASS=$@

########
# test #
########

edit_xml:
	@${PYTHON3_CMD} ${RVX_DEVKIT_HOME}/util/run_xml_gui.py ${PLATFORM_XML_FILE} -name ${PLATFORM_NAME} --detach

test: test_rtl_app

verify: verify_rtl_app

.PHONY: imp_fpga

